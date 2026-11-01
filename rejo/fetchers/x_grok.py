"""X without the X API: xAI's `x_search` tool finds the posts, X's public syndication
endpoint supplies their exact text.

Same backend Hermes' `x_search` uses (~/.hermes/hermes-agent/tools/x_search_tool.py),
called directly so there is no agent loop paying for a second model. Note from that
code: a SuperGrok/OAuth bearer answers without citations, so this needs a metered
XAI_API_KEY.

Cheapness:
  - 10 handles per call (the tool's maximum): 711 accounts = 72 calls per full sweep;
  - only the window since the last sweep (from_date);
  - low reasoning effort, and the model's prose answer is discarded;
  - cadence by tier (see `due`), so excluded/off-stack accounts are swept rarely.

Fidelity: only post URLs that xAI *cites* are kept, and each is re-read from
cdn.syndication.twimg.com, which returns the verbatim text, author and timestamp.
A cited URL that does not resolve to a post by the requested handle is dropped, so a
hallucinated post cannot enter the store.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx

from rejo.config import settings
from rejo.fetchers.base import NeedsCredential, RawItem, parse_date, utcnow

log = logging.getLogger(__name__)

XAI_URL = "https://api.x.ai/v1/responses"
SYNDICATION = "https://cdn.syndication.twimg.com/tweet-result?id={id}&token=a&lang=en"
MAX_HANDLES = 10
_STATUS = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d+)")

# How often a handle is swept, by tracker tier (hours). Tier X / off-stack: weekly.
CADENCE_H = {"A": 12, "B": 24, "C": 48, "U": 48, "X": 168, None: 72}

PROMPT = ("Use X search to list every post published by {handles} between {start} and {end} (UTC). Include "
          "original posts and quote-posts; skip pure reposts. Cite each post you find by its URL. Do not summarise.")


def due(tier: str | None, off_stack: bool, last: datetime | None, now: datetime) -> bool:
    hours = CADENCE_H["X"] if off_stack and tier != "A" else CADENCE_H.get(tier, CADENCE_H[None])
    return last is None or now - last >= timedelta(hours=hours)


async def search_handles(client: httpx.AsyncClient, handles: list[str], since: datetime) -> tuple[list[str], dict]:
    """Status URLs xAI cites for these handles since `since`, plus usage."""
    key = getattr(settings(), "xai_api_key", None)
    if not key:
        raise NeedsCredential("XAI_API_KEY")
    start, end = since.date().isoformat(), utcnow().date().isoformat()
    payload = {
        "model": settings().xai_model,
        "input": [{"role": "user", "content": PROMPT.format(
            handles=", ".join(f"@{h}" for h in handles[:MAX_HANDLES]), start=start, end=end)}],
        "tools": [{"type": "x_search", "allowed_x_handles": handles[:MAX_HANDLES], "from_date": start, "to_date": end}],
        "store": False,
    }
    if "non-reasoning" not in payload["model"]:
        payload["reasoning"] = {"effort": "low"}
    r = await client.post(XAI_URL, json=payload, headers={"Authorization": f"Bearer {key}"}, timeout=180)
    r.raise_for_status()
    data = r.json()
    urls = [c if isinstance(c, str) else c.get("url", "") for c in data.get("citations") or []]
    for item in data.get("output", []) or []:
        for content in item.get("content", []) or []:
            urls += [a.get("url", "") for a in content.get("annotations", []) or [] if a.get("type") == "url_citation"]
    return list(dict.fromkeys(u for u in urls if _STATUS.search(u or ""))), data.get("usage") or {}


async def read_post(client: httpx.AsyncClient, url: str) -> dict | None:
    m = _STATUS.search(url)
    if not m:
        return None
    try:
        r = await client.get(SYNDICATION.format(id=m.group(2)))
    except httpx.HTTPError:
        return None
    if r.status_code != 200 or not r.text.startswith("{"):
        return None
    d = r.json()
    if d.get("__typename") not in ("Tweet", None) or not d.get("text"):
        return None
    return d


async def fetch_group(client: httpx.AsyncClient, handles: list[str], since: datetime) -> tuple[dict[str, list[RawItem]], dict]:
    """handle (lower-case) -> verified items. Posts by handles outside the group are discarded."""
    urls, usage = await search_handles(client, handles, since)
    wanted = {h.lower() for h in handles}
    out: dict[str, list[RawItem]] = {h: [] for h in wanted}
    dropped = 0
    for url in urls:
        d = await read_post(client, url)
        author = ((d or {}).get("user") or {}).get("screen_name", "").lower()
        created = parse_date((d or {}).get("created_at"))
        if not d or author not in wanted or created is None or created < since - timedelta(days=1):
            dropped += 1
            continue
        text = d["text"]
        quoted = (d.get("quoted_tweet") or {}).get("text")
        body = text + (f"\n\nQuoting @{d['quoted_tweet']['user']['screen_name']}: {quoted}" if quoted else "")
        links = [u.get("expanded_url") for u in (d.get("entities") or {}).get("urls", []) if u.get("expanded_url")]
        out[author].append(RawItem(
            external_id=d["id_str"], title=re.sub(r"\s+", " ", text)[:140], body=body,
            url=f"https://x.com/{author}/status/{d['id_str']}", published_at=created, author=f"@{author}",
            kind="post", meta={"via": "xai_x_search", "likes": d.get("favorite_count"), "links": links},
        ))
        await asyncio.sleep(0.2)
    usage = {**usage, "cited": len(urls), "dropped_unverified": dropped,
             "usd": float(usage.get("cost_in_usd_ticks") or 0) / 1e10}
    return out, usage

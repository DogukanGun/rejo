"""X via twitterapi.io: the cheap backend (~$0.15 per 1,000 tweets, vs $5 per 1,000 for the
official API or xAI x_search).

One advanced-search query covers up to GROUP handles: `(from:a OR from:b ...) since_time:<unix>`,
paged 20 tweets at a time until the window is exhausted. You pay per tweet returned, so the
only levers that matter are (1) never re-reading a window (since_time = last sweep) and (2) the
tier cadence in x_grok.due(). Retweets are excluded in the query.

Third-party scraper of public posts: if the vendor disappears, switch X_PROVIDER back to xai or xapi.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

import httpx

from rejo.config import settings
from rejo.fetchers.base import NeedsCredential, RawItem, parse_date

log = logging.getLogger(__name__)

URL = "https://api.twitterapi.io/twitter/tweet/advanced_search"
GROUP = 20               # handles per query (keeps the query well under length limits)
MAX_PAGES = 25           # 500 tweets per group per sweep, a runaway guard
USD_PER_TWEET = 0.00015  # published rate; booked as an estimate since the API returns no cost
MIN_USD_PER_CALL = 0.00015


async def fetch_group(client: httpx.AsyncClient, handles: list[str], since: datetime) -> tuple[dict[str, list[RawItem]], dict]:
    key = settings().twitterapi_key
    if not key:
        raise NeedsCredential("TWITTERAPI_KEY")
    wanted = {h.lower(): h for h in handles}
    q = "(" + " OR ".join(f"from:{h}" for h in handles) + f") since_time:{int(since.timestamp())} -filter:retweets"
    out: dict[str, list[RawItem]] = {h: [] for h in wanted}
    cursor, calls, n = "", 0, 0
    for _ in range(MAX_PAGES):
        r = await client.get(URL, params={"query": q, "queryType": "Latest", "cursor": cursor},
                             headers={"X-API-Key": key}, timeout=60)
        r.raise_for_status()
        data = r.json()
        calls += 1
        for t in data.get("tweets") or []:
            author = ((t.get("author") or {}).get("userName") or "").lower()
            created = parse_date(t.get("createdAt"))
            if author not in out or created is None:
                continue
            text = t.get("text") or ""
            quoted = (t.get("quoted_tweet") or {}).get("text")
            body = text + (f"\n\nQuoting: {quoted}" if quoted else "")
            out[author].append(RawItem(
                external_id=str(t["id"]), title=re.sub(r"\s+", " ", text)[:140], body=body,
                url=t.get("url") or f"https://x.com/{author}/status/{t['id']}", published_at=created,
                author=f"@{author}", kind="post",
                meta={"via": "twitterapi.io", "likes": t.get("likeCount"), "views": t.get("viewCount"),
                      "is_reply": t.get("isReply")},
            ))
            n += 1
        if not data.get("has_next_page") or not data.get("next_cursor"):
            break
        cursor = data["next_cursor"]
    usd = max(n * USD_PER_TWEET, calls * MIN_USD_PER_CALL)
    return out, {"calls": calls, "tweets": n, "usd": round(usd, 6), "cited": n, "dropped_unverified": 0}

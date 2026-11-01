"""Fetch a page or PDF once and keep it. Refusals are facts too: robots.txt disallows, bot walls, logins and paywalls
are recorded as the document's `access` and the harness moves on to another source. Nothing here retries around a
challenge, replays cookies or pretends to be a browser."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from urllib import robotparser
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import Document, session
from rejo.fetchers.base import http_client, html_to_text
from rejo.harness import origin

log = logging.getLogger("rejo.harness")
MAX_BYTES = 12_000_000
MAX_TEXT = 400_000
FRESH = timedelta(days=30)        # an ok page is re-fetched after this
REFUSED_FRESH = timedelta(days=7)  # a refusal is respected this long before asking again
ROBOTS_TTL = 24 * 3600
AGENT_TOKEN = "rejo"
CHALLENGE = re.compile(
    r"(just a moment\.\.\.|attention required! \| cloudflare|cf-chl-|cf_chl_|checking your browser|"
    r"enable javascript and cookies to continue|px-captcha|captcha-delivery|are you a robot|"
    r"access denied</title>|request unsuccessful\. incapsula|perimeterx|ddos protection by)", re.I)
PAYWALL = re.compile(r"(subscribe to continue reading|to continue reading,? (please )?(subscribe|log in|sign in)|"
                     r"this content is for subscribers)", re.I)
_robots: dict[str, tuple[float, robotparser.RobotFileParser | None]] = {}
_client: tuple[object, httpx.AsyncClient] | None = None


def client() -> httpx.AsyncClient:
    """One polite (throttled) client per event loop."""
    global _client
    loop_ = asyncio.get_running_loop()
    if _client is None or _client[0] is not loop_ or _client[1].is_closed:
        _client = (loop_, http_client())
    return _client[1]


def _ua(url: str) -> str:
    return settings().sec_user_agent if "sec.gov" in url else settings().user_agent


async def robots_allows(url: str) -> bool:
    """RFC 9309: a missing robots.txt (4xx) allows everything; an unreachable one (5xx) allows nothing."""
    p = urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    hit = _robots.get(base)
    if hit is None or time.monotonic() - hit[0] > ROBOTS_TTL:
        rp: robotparser.RobotFileParser | None = robotparser.RobotFileParser()
        try:
            r = await client().get(f"{base}/robots.txt", headers={"User-Agent": _ua(url)}, timeout=15)
            if r.status_code >= 500:
                rp = None
            elif r.status_code >= 400:
                rp.parse([])
            else:
                rp.parse(r.text.splitlines())
        except httpx.HTTPError:
            rp = None
        _robots[base] = hit = (time.monotonic(), rp)
    rp = hit[1]
    if rp is None:
        return False
    return rp.can_fetch(AGENT_TOKEN, url) and rp.can_fetch(settings().user_agent, url)


def _pdf_text(data: bytes) -> str | None:
    try:
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages[:150]]
        return "".join(f"\n\f[page {i + 1}]\n{t}" for i, t in enumerate(pages))
    except Exception as exc:
        log.info("pdf parse: %s", exc)
        return None


def _title(raw: str) -> str | None:
    m = re.search(r"<title[^>]*>(.*?)</title>", raw[:20000], re.S | re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip()[:300] if m else None


def _published(raw: str) -> datetime | None:
    m = re.search(r'(?:article:published_time|datePublished|pubdate|publish-date)["\']?\s*(?:content=|:)\s*["\']'
                  r'(\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+)?(?:Z|[+-]\d{2}:?\d{2})?)', raw[:60000], re.I)
    if not m:
        return None
    try:
        d = datetime.fromisoformat(m.group(1).replace("Z", "+00:00").replace(" ", "T"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


async def _store(url: str, **values) -> Document:
    canon = origin.canonical_url(url)
    values.setdefault("publisher", origin.domain(url))
    values["retrieved_at"] = datetime.now(timezone.utc)
    async with session() as s:
        await s.execute(insert(Document).values(canonical_url=canon, **values).on_conflict_do_update(
            index_elements=[Document.canonical_url], set_=values))
        await s.commit()
        doc = await s.scalar(select(Document).where(Document.canonical_url == canon))
        s.expunge(doc)
        return doc


async def cached(url: str) -> Document | None:
    async with session() as s:
        doc = await s.scalar(select(Document).where(Document.canonical_url == origin.canonical_url(url)))
        if doc is not None:
            s.expunge(doc)
        return doc


async def fetch(url: str) -> Document:
    """The document for a URL: from the cache when fresh, else fetched politely. Check `.access` before `.text`."""
    if not url.startswith(("http://", "https://")):
        return Document(canonical_url=url, access="error", text=None)
    doc = await cached(url)
    now = datetime.now(timezone.utc)
    if doc is not None and doc.retrieved_at and now - doc.retrieved_at < (FRESH if doc.access == "ok" else REFUSED_FRESH):
        return doc
    if not await robots_allows(url):
        return await _store(url, access="robots", text=None, http_status=None)
    try:
        r = await client().get(url, headers={"User-Agent": _ua(url), "Accept": "text/html,application/pdf,*/*"},
                               timeout=httpx.Timeout(40.0, connect=10.0))
    except httpx.HTTPError as exc:
        return await _store(url, access="error", text=None, http_status=None, mime=type(exc).__name__)
    raw_head = r.text[:30000] if "pdf" not in r.headers.get("content-type", "").lower() else ""
    if r.status_code in (401, 403, 407, 429, 451) or CHALLENGE.search(raw_head):
        return await _store(url, access="blocked", text=None, http_status=r.status_code, final_url=str(r.url))
    if r.status_code == 402 or (r.status_code == 200 and PAYWALL.search(raw_head) and len(raw_head) < 25000):
        return await _store(url, access="paywall", text=None, http_status=r.status_code, final_url=str(r.url))
    if r.status_code != 200 or len(r.content) > MAX_BYTES:
        return await _store(url, access="error", text=None, http_status=r.status_code, final_url=str(r.url))
    ctype = r.headers.get("content-type", "").lower()
    if "pdf" in ctype or r.content[:5] == b"%PDF-":
        text, mime, title, published = await asyncio.to_thread(_pdf_text, r.content), "application/pdf", None, None
    elif "html" in ctype or "xml" in ctype or r.text.lstrip()[:1] == "<":
        text, mime, title, published = html_to_text(r.text), "text/html", _title(r.text), _published(r.text)
    else:
        text, mime, title, published = r.text, ctype.split(";")[0] or "text/plain", None, None
    if not text or not text.strip():
        return await _store(url, access="error", text=None, http_status=r.status_code, final_url=str(r.url), mime=mime)
    text = text[:MAX_TEXT]
    return await _store(url, access="ok", text=text, http_status=200, final_url=str(r.url), mime=mime, title=title,
                        published_at=published, content_hash=hashlib.sha256(text.encode()).hexdigest(),
                        origin_key=origin.origin_key(url, text))

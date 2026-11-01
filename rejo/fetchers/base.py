"""The contract every fetcher implements, plus the text helpers they share.

A fetcher is keyed by *access method* (rss, x, edgar, ...), not by source: a
source row says which method reaches it and with which endpoint/params, so a
thousand sources map onto a couple of dozen fetchers. Fetchers produce
`RawItem`s and nothing else; storage, dedupe and extraction never learn where
an item came from.

Ported from dragonfly/source/fetcher/base.py (RawItem, html_to_text, clean_text).
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import html
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Protocol

import httpx

from rejo.config import settings

log = logging.getLogger(__name__)

_SKIP = frozenset({"script", "style", "noscript", "svg", "form", "button", "nav", "footer", "header", "aside"})
_BLOCK = frozenset({"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre",
                    "section", "article", "figcaption", "tr", "table", "hr"})


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag in _BLOCK:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.chunks.append(data)


def html_to_text(raw: str | None) -> str:
    """Readable, paragraphed text from HTML (or plain text, unchanged)."""
    if not raw:
        return ""
    if "<" not in raw:
        return clean_text(raw)
    p = _Text()
    try:
        p.feed(raw)
        p.close()
    except Exception:
        return clean_text(raw)
    lines = (" ".join(line.split()) for line in "".join(p.chunks).splitlines())
    return "\n".join(line for line in lines if line)


def clean_text(raw: object) -> str:
    return " ".join(html.unescape(str(raw)).split()) if raw else ""


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = str(raw).strip()
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def days_ago(days: int) -> datetime:
    return utcnow() - timedelta(days=max(0, days))


def content_hash(title: str, url: str, body: str = "") -> str:
    """Item identity. Title + URL as in dragonfly; for URL-less snapshots (datasets,
    page monitors) the body participates so a changed page is a new item."""
    key = f"{title.strip()}|{url.strip()}"
    if body:
        key += "|" + hashlib.sha256(body.encode("utf-8")).hexdigest()
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class RawItem:
    external_id: str
    title: str
    url: str
    published_at: datetime
    body: str = ""
    author: str | None = None
    kind: str = "article"
    meta: dict[str, Any] = field(default_factory=dict)
    hash_body: bool = False  # snapshots: include body in identity

    @property
    def hash(self) -> str:
        return content_hash(self.title, self.url, self.body if self.hash_body else "")


class FetchError(RuntimeError):
    """Transport or protocol failure; worth retrying next run."""


class NeedsCredential(RuntimeError):
    """The method needs an env var that is not set; fixed by configuration, not retries."""


@dataclass(slots=True)
class Target:
    """What a fetcher needs from a source row (decoupled from the ORM)."""

    source_id: str
    name: str
    endpoint: str | None
    params: dict[str, Any]
    since: datetime
    # Per-source feed state (sources.feed_state): HTTP validators per URL, the feed's WebSub hub. Fetchers update it.
    state: dict[str, Any] = field(default_factory=dict)


class Fetcher(Protocol):
    method: str

    async def fetch(self, client: httpx.AsyncClient, target: Target) -> list[RawItem]: ...


# Minimum seconds between requests to one host (polite crawling; some hosts 429 fast).
HOST_INTERVAL = {"www.reddit.com": 6.5, "reddit.com": 6.5, "www.sec.gov": 0.15, "data.sec.gov": 0.15,
                 "efts.sec.gov": 0.25, "api.github.com": 0.5, "itunes.apple.com": 0.5, "export.arxiv.org": 3.0,
                 "news.google.com": 1.0, "api.gdeltproject.org": 5.0, "pypistats.org": 1.0}
DEFAULT_INTERVAL = 0.25


class ThrottledTransport(httpx.AsyncBaseTransport):
    """Serialises requests per host with a minimum interval, and retries 429/503 with backoff."""

    def __init__(self) -> None:
        self._inner = httpx.AsyncHTTPTransport(retries=1)
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        lock = self._locks.setdefault(host, asyncio.Lock())
        interval = HOST_INTERVAL.get(host, DEFAULT_INTERVAL)
        for attempt in range(4):
            async with lock:
                wait = self._last.get(host, 0) + interval - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last[host] = time.monotonic()
            resp = await self._inner.handle_async_request(request)
            if resp.status_code not in (429, 503) or attempt == 3:
                return resp
            await resp.aclose()
            retry_after = resp.headers.get("retry-after") or resp.headers.get("x-ratelimit-reset") or ""
            try:
                delay = float(retry_after) + 1
            except ValueError:
                delay = interval * 4 * (2 ** attempt)
            await asyncio.sleep(min(delay, 60))
        return resp

    async def aclose(self) -> None:
        await self._inner.aclose()


def http_client(**kw) -> httpx.AsyncClient:
    s = settings()
    headers = {"User-Agent": s.user_agent, "Accept-Language": "en-US,en;q=0.8"}
    headers.update(kw.pop("headers", {}))
    return httpx.AsyncClient(
        timeout=httpx.Timeout(s.http_timeout, connect=10.0),
        headers=headers,
        follow_redirects=True,
        transport=ThrottledTransport(),
        **kw,
    )


async def get(client: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    try:
        r = await client.get(url, **kw)
    except httpx.HTTPError as exc:
        raise FetchError(f"{type(exc).__name__}: {url}") from exc
    if r.status_code >= 400:
        raise FetchError(f"HTTP {r.status_code}: {url}")
    return r


async def cond_get(client: httpx.AsyncClient, url: str, target: Target, **kw) -> httpx.Response | None:
    """GET that sends the validators from the last 200 (ETag / Last-Modified). None means 304: nothing changed,
    and the publisher spent almost nothing serving it, which is what makes polling every minute polite."""
    seen = target.state.setdefault("http", {}).get(url) or {}
    headers = dict(kw.pop("headers", {}) or {})
    if seen.get("etag"):
        headers["If-None-Match"] = seen["etag"]
    if seen.get("lm"):
        headers["If-Modified-Since"] = seen["lm"]
    try:
        r = await client.get(url, headers=headers, **kw)
    except httpx.HTTPError as exc:
        raise FetchError(f"{type(exc).__name__}: {url}") from exc
    if r.status_code == 304:
        target.state["not_modified"] = target.state.get("not_modified", 0) + 1
        return None
    if r.status_code >= 400:
        raise FetchError(f"HTTP {r.status_code}: {url}")
    v = {k: r.headers[h] for k, h in (("etag", "etag"), ("lm", "last-modified")) if r.headers.get(h)}
    if v:
        target.state["http"][url] = v
    else:
        target.state["http"].pop(url, None)
    return r

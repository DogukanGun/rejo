"""RSS / Atom: the access method behind most sources.

Substack, WordPress blogs, newsrooms, subreddits (`/.rss`), YouTube channels
(`feeds/videos.xml`), podcasts, Medium tags, GitHub releases (`releases.atom`),
Google News queries and headline feeds of licensed outlets all arrive here.

Discovery (used by the resolver) is ported from
dragonfly/source/logic/discovery/feeds_generic.py: the URL itself, then
`<link rel="alternate">`, then the usual paths.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

import httpx

from rejo.fetchers.base import RawItem, Target, clean_text, cond_get, get, html_to_text, parse_date

COMMON_PATHS = ("/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/feed/", "/blog/feed",
                "/news/feed", "/blog/rss.xml", "/en/rss.xml", "/rss/news")
_LINK = re.compile(r"<link\b[^>]*>", re.I)
_ATTR = re.compile(r'(\w[\w-]*)\s*=\s*("([^"]*)"|\'([^\']*)\')')
_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+xml")
_ATOM = "{http://www.w3.org/2005/Atom}"
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
_DC_DATE = "{http://purl.org/dc/elements/1.1/}date"
_DC_CREATOR = "{http://purl.org/dc/elements/1.1/}creator"
_MEDIA_DESC = "{http://search.yahoo.com/mrss/}group/{http://search.yahoo.com/mrss/}description"
_PODCAST_TRANSCRIPT = "{https://podcastindex.org/namespace/1.0}transcript"


def looks_like_feed(body: str) -> bool:
    head = body.lstrip()[:600].lower()
    return ("<rss" in head or "<feed" in head or "<rdf" in head) and (head.startswith("<?xml") or head.startswith(("<rss", "<feed", "<rdf")))


def advertised_feeds(page_html: str, base_url: str) -> list[str]:
    found: list[str] = []
    for tag in _LINK.findall(page_html):
        a = {m.group(1).lower(): (m.group(3) if m.group(3) is not None else m.group(4)) for m in _ATTR.finditer(tag)}
        if "alternate" in (a.get("rel") or "").lower() and (a.get("type") or "").lower() in _FEED_TYPES and a.get("href"):
            found.append(urljoin(base_url, a["href"]))
    # Comment feeds are noise.
    return [u for u in dict.fromkeys(found) if "comments" not in u.lower()]


def _t(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def parse_feed(xml_text: str, base_url: str = "") -> list[dict]:
    """Entries of RSS 2.0 / RSS 1.0 / Atom. Entries without a date get None (caller decides)."""
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    out: list[dict] = []
    if root.tag == f"{_ATOM}feed":
        for e in root.iter(f"{_ATOM}entry"):
            link = next((l.get("href") for l in e.findall(f"{_ATOM}link") if l.get("rel", "alternate") == "alternate"), None)
            body = _t(e.find(f"{_ATOM}content")) or _t(e.find(f"{_ATOM}summary")) or _t(e.find(_MEDIA_DESC))
            out.append({
                "id": _t(e.find(f"{_ATOM}id")) or link,
                "title": clean_text(_t(e.find(f"{_ATOM}title"))),
                "url": urljoin(base_url, link) if link else "",
                "date": parse_date(_t(e.find(f"{_ATOM}published")) or _t(e.find(f"{_ATOM}updated"))),
                "body": body,
                "author": _t(e.find(f"{_ATOM}author/{_ATOM}name")) or None,
            })
    else:
        for e in root.iter():
            if e.tag.rsplit("}", 1)[-1] != "item":
                continue
            c = {ch.tag.rsplit("}", 1)[-1]: ch for ch in e}
            link = _t(c.get("link"))
            if not link and c.get("enclosure") is not None:
                link = c["enclosure"].get("url", "")
            transcript = e.find(_PODCAST_TRANSCRIPT)
            out.append({
                "id": _t(c.get("guid")) or link,
                "title": clean_text(_t(c.get("title"))),
                "url": urljoin(base_url, link) if link else "",
                "date": parse_date(_t(c.get("pubDate")) or _t(e.find(_DC_DATE))),
                "body": _t(e.find(_CONTENT)) or _t(c.get("description")),
                "author": _t(e.find(_DC_CREATOR)) or None,
                "transcript_url": transcript.get("url") if transcript is not None else None,
            })
    return [x for x in out if x["title"] and x["url"]]


async def discover(client: httpx.AsyncClient, site: str) -> str | None:
    """The feed URL for a site, or None when it answers but publishes none."""
    try:
        page = await client.get(site)
    except httpx.HTTPError:
        page = None
    candidates: list[str] = []
    if page is not None:
        final = str(page.url)
        if page.status_code == 200 and looks_like_feed(page.text):
            return final
        if page.status_code == 200:
            candidates += advertised_feeds(page.text, final)
        base = final
    else:
        base = site
    root = f"{urlparse(base).scheme}://{urlparse(base).netloc}"
    path = urlparse(base).path.rstrip("/")
    if path:  # section feeds first (/tech-industry/feed), then site-wide
        candidates += [f"{root}{path}{p}" for p in ("/feed", "/rss", "/feed.xml", "/rss.xml")]
    candidates += [urljoin(root, p) for p in COMMON_PATHS]
    for url in dict.fromkeys(candidates):
        if await is_live_feed(client, url):
            return url
    return None


async def is_live_feed(client: httpx.AsyncClient, url: str) -> bool:
    try:
        r = await client.get(url, headers={"Accept": "application/rss+xml, application/atom+xml, */*;q=0.5"})
    except httpx.HTTPError:
        return False
    if r.status_code != 200 or not looks_like_feed(r.text):
        return False
    try:
        # A releases feed of a repo that has not cut a release yet is valid and live, just empty.
        return len(parse_feed(r.text, str(r.url))) > 0 or url.endswith("/releases.atom")
    except ET.ParseError:
        return False


_HUB = re.compile(r"<(?:atom:)?link\b[^>]*>", re.I)


def websub_hub(xml: str) -> tuple[str, str | None] | None:
    """(hub, self) when the feed advertises a WebSub hub (WordPress, Blogger, YouTube, Medium, many newsrooms)."""
    hub = topic = None
    for tag in _HUB.findall(xml[:20000]):
        rel = re.search(r'rel=["\']([^"\']+)', tag)
        href = re.search(r'href=["\']([^"\']+)', tag)
        if not (rel and href):
            continue
        if rel.group(1) == "hub":
            hub = html.unescape(href.group(1))
        elif rel.group(1) == "self":
            topic = html.unescape(href.group(1))
    return (hub, topic) if hub and hub.startswith("https://") else None


class RssFetcher:
    """params: feeds (extra URLs), episode_filter (regex on title), kind, full_text (bool)."""

    method = "rss"

    async def fetch(self, client: httpx.AsyncClient, target: Target) -> list[RawItem]:
        urls = [u for u in [target.endpoint, *target.params.get("feeds", [])] if u]
        pattern = re.compile(target.params["episode_filter"]) if target.params.get("episode_filter") else None
        items: list[RawItem] = []
        for url in dict.fromkeys(urls):
            r = await cond_get(client, url, target, headers={"Accept": "application/rss+xml, application/atom+xml, */*;q=0.5"})
            if r is None:
                continue
            if url == target.endpoint and (hub := websub_hub(r.text)):
                target.state["websub"] = {**(target.state.get("websub") or {}), "hub": hub[0], "topic": hub[1] or url}
            for e in parse_feed(r.text, str(r.url)):
                date = e["date"]
                if date is None or date < target.since:
                    continue
                if pattern and not pattern.search(e["title"]):
                    continue
                meta = {"feed": url}
                if e.get("transcript_url"):
                    meta["transcript_url"] = e["transcript_url"]
                items.append(RawItem(
                    external_id=e["id"], title=e["title"], url=e["url"], published_at=date,
                    body=html_to_text(e["body"]), author=e.get("author"),
                    kind=target.params.get("kind", "article"), meta=meta,
                ))
        return items

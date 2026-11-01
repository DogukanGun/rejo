"""Sites with no feed and no API.

Two modes:
  web_links  a newsroom / list page: article-looking same-site links become items
             (title = link text; date = first seen). Optional article fetch fills the body.
  web_page   a page whose *content* is the signal (pricing pages, rig counts, queue
             reports): one snapshot item per change, so a price change becomes evidence.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from rejo.fetchers.base import FetchError, RawItem, Target, clean_text, get, html_to_text, utcnow

_ARTICLEISH = re.compile(r"/(20\d{2}/|news/|blog/|press|article|stories/|insights/|research/|posts?/|releases?/)|-[a-z0-9]+-[a-z0-9]+-[a-z0-9]+", re.I)
_SKIP = re.compile(r"(/tag/|/category/|/author/|/page/\d|login|subscribe|privacy|cookie|terms|careers|contact|#|\.(pdf|jpg|png|zip)$)", re.I)


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, clean_text(" ".join(self._text))))
            self._href = None


def article_links(page_html: str, base_url: str, path_prefix: str | None = None) -> list[tuple[str, str]]:
    p = _Links()
    try:
        p.feed(page_html)
    except Exception:
        return []
    host = urlparse(base_url).netloc.removeprefix("www.")
    seen: dict[str, str] = {}
    for href, text in p.links:
        url = urljoin(base_url, href).split("#")[0]
        u = urlparse(url)
        if u.netloc.removeprefix("www.") != host or _SKIP.search(url) or len(text.split()) < 4:
            continue
        if path_prefix and not u.path.startswith(path_prefix):
            continue
        if not _ARTICLEISH.search(u.path):
            continue
        seen.setdefault(url, text)
    return list(seen.items())


class WebLinksFetcher:
    """params.path_prefix, params.fetch_articles (bool, default True), params.max_articles."""

    method = "web_links"

    async def fetch(self, client: httpx.AsyncClient, target: Target) -> list[RawItem]:
        r = await get(client, target.endpoint)
        links = article_links(r.text, str(r.url), target.params.get("path_prefix"))
        items = []
        for url, title in links[: target.params.get("max_articles", 25)]:
            body = ""
            if target.params.get("fetch_articles", True):
                try:
                    body = html_to_text((await get(client, url)).text)[:40000]
                except FetchError:
                    pass
            # No reliable date on list pages: first-seen time. The store's content hash keeps it from repeating.
            items.append(RawItem(external_id=url, title=title, url=url, body=body, published_at=utcnow(),
                                 meta={"dated": "first_seen"}))
        return items


class WebPageFetcher:
    """Snapshot of one page's main text; a new item only when the text changes."""

    method = "web_page"

    async def fetch(self, client: httpx.AsyncClient, target: Target) -> list[RawItem]:
        r = await get(client, target.endpoint)
        text = html_to_text(r.text)[:60000]
        if not text:
            return []
        now = utcnow()
        return [RawItem(external_id=f"{target.endpoint}@{now.date()}", title=f"{target.name} — page snapshot",
                        url=target.endpoint, body=text, published_at=now, kind="snapshot", hash_body=True)]

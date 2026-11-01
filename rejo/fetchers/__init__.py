"""The single fetcher registry: access method -> fetcher."""

from rejo.fetchers.apis import (
    ArxivFetcher,
    EdgarCurrentFetcher,
    EdgarFetcher,
    EdgarFullTextFetcher,
    FederalRegisterFetcher,
    HackerNewsFetcher,
    HuggingFaceFetcher,
    KalshiFetcher,
    OpenAlexFetcher,
    OpenRouterFetcher,
    PackageStatsFetcher,
    PolymarketFetcher,
    XFetcher,
)
from rejo.fetchers.base import Fetcher
from rejo.fetchers.rss import RssFetcher
from rejo.fetchers.web import WebLinksFetcher, WebPageFetcher
from rejo.fetchers.bluesky import BlueskyFetcher

FETCHERS: dict[str, Fetcher] = {
    f.method: f
    for f in (
        RssFetcher(), HackerNewsFetcher(), XFetcher(), ArxivFetcher(), OpenAlexFetcher(), PolymarketFetcher(),
        KalshiFetcher(), EdgarFetcher(), EdgarCurrentFetcher(), EdgarFullTextFetcher(), FederalRegisterFetcher(), HuggingFaceFetcher(), OpenRouterFetcher(),
        PackageStatsFetcher(), WebLinksFetcher(), WebPageFetcher(), BlueskyFetcher(),
    )
}

# Methods that are catalogued but never fetched automatically.
NON_FETCHING = {"licensed", "manual"}

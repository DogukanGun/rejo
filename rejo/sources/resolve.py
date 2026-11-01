"""Find a working machine access point for every source, and prove it answers.

For each source the resolver builds candidate fetch targets from (in order)
the curated spec, channel rules (X handle, subreddit RSS, YouTube channel
feed, podcast RSS by Apple ID, GitHub releases, SEC CIKs) and feed discovery
on the sheet URL(s), then *probes* every candidate live. Only targets that
answered are stored; the status says how complete the coverage is:

  resolved          every part of the source has a live target
  partial           some targets answered, some did not
  needs_credential  the access method needs a key we do not have (auth = env var)
  licensed          paid/contract source; any stored targets are headline-level
  manual            no automated access by design (ToS / Cloudflare / contract)
  fallback          the site blocks bots or has no feed; headlines via a Google News site: query
  dead              nothing answered

    uv run python -m rejo.sources.resolve --all            # everything
    uv run python -m rejo.sources.resolve --channel Podcasts
    uv run python -m rejo.sources.resolve --unresolved     # retry the gaps
Writes data/resolution-report.csv.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import logging
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import Source, session
from rejo.fetchers import FETCHERS
from rejo.fetchers.base import FetchError, NeedsCredential, Target, http_client, utcnow
from rejo.fetchers.rss import discover, is_live_feed
from rejo.fetchers.web import article_links
from rejo.sources.curated import CURATED, TICKERS

log = logging.getLogger(__name__)

YT_HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15",
              "Cookie": "CONSENT=YES+cb; SOCS=CAI", "Accept-Language": "en-US,en;q=0.8"}
_YT_ID = re.compile(r'"(?:browseId|externalId|channelId)":"(UC[A-Za-z0-9_-]{22})"')
_URL = re.compile(r"(https?://[^\s;,)]+|(?<![\w@/])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s;,)]*)?)", re.I)


def sheet_urls(raw: str | None) -> list[str]:
    if not raw:
        return []
    out = []
    for m in _URL.findall(raw):
        u = m if m.startswith("http") else f"https://{m}"
        if any(bad in u for bad in ("podcastindex.org/search", "x.com/", "twitter.com/")):
            continue
        out.append(u.rstrip("."))
    return list(dict.fromkeys(out))


class Resolver:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.c = client
        self._sec_tickers: dict[str, str] | None = None

    # ------------------------------------------------------------------ probes
    async def probe(self, t: dict, name: str) -> tuple[bool, str]:
        """(answered, note). API methods run a real fetch over a 30-day window."""
        method, endpoint = t["method"], t.get("endpoint")
        try:
            if method == "rss":
                return (await is_live_feed(self.c, endpoint)), "feed"
            if method == "web_links":
                r = await self.c.get(endpoint)
                if r.status_code != 200:
                    return False, f"HTTP {r.status_code}"
                n = len(article_links(r.text, str(r.url), t.get("params", {}).get("path_prefix")))
                return n > 0, f"{n} article links"
            if method == "web_page":
                r = await self.c.get(endpoint)
                return r.status_code == 200 and len(r.text) > 500, f"HTTP {r.status_code}"
            fetcher = FETCHERS[method]
            target = Target(source_id="probe", name=name, endpoint=endpoint, params=t.get("params", {}),
                            since=utcnow() - timedelta(days=30))
            items = await fetcher.fetch(self.c, target)
            return True, f"{len(items)} items/30d"
        except NeedsCredential as exc:
            return False, f"needs {exc}"
        except (httpx.HTTPError, FetchError, ET.ParseError, KeyError, ValueError) as exc:
            return False, f"{type(exc).__name__}: {str(exc)[:120]}"

    # ------------------------------------------------------------------ discovery helpers
    async def discover_url(self, url: str) -> dict | None:
        """One sheet/curated URL -> a target, or None."""
        u = urlparse(url)
        if u.netloc.endswith("github.com"):
            parts = [p for p in u.path.split("/") if p]
            if len(parts) >= 2:
                return {"method": "rss", "endpoint": f"https://github.com/{parts[0]}/{parts[1]}/releases.atom",
                        "params": {"kind": "release"}}
            if len(parts) == 1:
                return await self.github_org(parts[0])
        if "medium.com/tag/" in url:
            return {"method": "rss", "endpoint": "https://medium.com/feed/tag/" + url.rstrip("/").rsplit("/", 1)[-1]}
        if (feed := await discover(self.c, url)) is not None:
            return {"method": "rss", "endpoint": feed}
        try:
            r = await self.c.get(url)
        except httpx.HTTPError:
            return None
        if r.status_code == 200 and article_links(r.text, str(r.url)):
            path = urlparse(str(r.url)).path.rstrip("/")
            return {"method": "web_links", "endpoint": str(r.url), "params": {"path_prefix": path or None}}
        return None

    async def github_org(self, org: str) -> dict | None:
        """An org row: releases of its most recently pushed repos that actually publish releases."""
        h = {"Accept": "application/vnd.github+json"}
        if settings().github_token:
            h["Authorization"] = f"Bearer {settings().github_token}"
        r = await self.c.get(f"https://api.github.com/orgs/{org}/repos?sort=pushed&per_page=12", headers=h)
        if r.status_code != 200:
            r = await self.c.get(f"https://api.github.com/users/{org}/repos?sort=pushed&per_page=12", headers=h)
        if r.status_code != 200:
            return None
        repos = sorted(r.json(), key=lambda x: -x.get("stargazers_count", 0))[:6]
        feeds = [f"https://github.com/{x['full_name']}/releases.atom" for x in repos]
        # Releases feed of the org's flagship repos; repos without releases simply yield nothing.
        return {"method": "rss", "endpoint": feeds[0], "params": {"feeds": feeds[1:], "kind": "release"}} if feeds else None

    async def youtube(self, url: str, extra: dict, name: str) -> dict | None:
        m = re.search(r"youtube\.com/(@[\w.-]+|channel/(UC[\w-]{22}))", url)
        cid = m.group(2) if m else None
        if m and cid is None:
            r = await self.c.get(f"https://www.youtube.com/{m.group(1)}", headers=YT_HEADERS)
            ids = _YT_ID.findall(r.text) if r.status_code == 200 else []
            cid = Counter(ids).most_common(1)[0][0] if ids else None
        if cid is None:
            # Handle did not resolve (sheet: "verify handle"): channel search, first result.
            r = await self.c.get(f"https://www.youtube.com/results?sp=EgIQAg%253D%253D&search_query={quote(name)}",
                                 headers=YT_HEADERS)
            ids = _YT_ID.findall(r.text) if r.status_code == 200 else []
            cid = ids[0] if ids else None
            if cid:
                extra = {**extra, "resolved_by": "channel search"}
        if cid is None:
            return None
        return {"method": "rss", "endpoint": f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
                "params": {"kind": "video", **extra}}

    async def podcast(self, src: Source, itunes_term: str | None) -> dict | None:
        extra = src.extra or {}
        params = {"kind": "episode"}
        if extra.get("episode_filter"):
            params["episode_filter"] = extra["episode_filter"]
        if extra.get("rss") and str(extra["rss"]).startswith("http") and await is_live_feed(self.c, extra["rss"]):
            return {"method": "rss", "endpoint": extra["rss"], "params": params}
        if extra.get("apple_id"):
            r = await self.c.get(f"https://itunes.apple.com/lookup?id={extra['apple_id']}&entity=podcast")
            feed = next((x.get("feedUrl") for x in r.json().get("results", []) if x.get("feedUrl")), None) if r.status_code == 200 else None
            if feed:
                return {"method": "rss", "endpoint": feed, "params": params}
        r = await self.c.get(f"https://itunes.apple.com/search?entity=podcast&limit=5&term={quote(itunes_term or src.name)}")
        if r.status_code == 200:
            for x in r.json().get("results", []):
                if x.get("feedUrl") and _same_show(src.name, x.get("collectionName", "")):
                    return {"method": "rss", "endpoint": x["feedUrl"], "params": params}
        return None

    async def sec_ciks(self, tickers: list[str]) -> dict[str, str]:
        if self._sec_tickers is None:
            r = await self.c.get("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": settings().sec_user_agent})
            self._sec_tickers = {v["ticker"]: str(v["cik_str"]) for v in r.json().values()}
        return {t: self._sec_tickers[t] for t in tickers if t in self._sec_tickers}

    async def fund_ciks(self, funds: list[str]) -> dict[str, str]:
        out = {}
        for f in funds:
            r = await self.c.get(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&type=13F-HR&output=atom&company={quote(f)}",
                                 headers={"User-Agent": settings().sec_user_agent})
            m = re.search(r"<cik>(\d+)</cik>", r.text) or re.search(r"CIK=(\d{6,10})", r.text)
            if m:
                out[f] = m.group(1)
            await asyncio.sleep(0.2)
        return out

    async def openalex_venue(self, name: str) -> str | None:
        r = await self.c.get(f"https://api.openalex.org/sources?search={quote(name)}&per-page=5&mailto=dogukangundogan5@gmail.com")
        res = r.json().get("results", []) if r.status_code == 200 else []
        res.sort(key=lambda x: -x.get("works_count", 0))
        return res[0]["id"].rsplit("/", 1)[-1] if res else None

    async def google_news_fallback(self, src: Source, spec: dict) -> tuple[dict, str] | None:
        """Headlines for a site that blocks bots: Google News restricted to its domain(s)."""
        from rejo.sources.curated import gnews

        domains = [urlparse(u).netloc.removeprefix("www.") for u in (spec.get("urls") or sheet_urls(src.url))]
        domains = list(dict.fromkeys(d for d in domains if d and "google.com" not in d))
        if not domains:
            return None
        t = gnews(" OR ".join(f"site:{d}" for d in domains))
        ok, note = await self.probe(t, src.name)
        return (t, note) if ok else None

    # ------------------------------------------------------------------ one source
    async def resolve(self, src: Source) -> dict[str, Any]:
        # Curated specs win; v2 sources carry their own spec on the row (rejo/sources/v2.py).
        spec = CURATED.get(src.id) or (src.extra or {}).get("spec") or {}
        candidates: list[dict] = []
        status_override = spec.get("status")
        notes: list[str] = [spec["note"]] if spec.get("note") else []
        auth = spec.get("auth")

        # Channel rules first.
        ch = src.channel
        if ch == "X":
            handle = (src.extra or {}).get("handle") or (src.url or "").rstrip("/").rsplit("/", 1)[-1]
            # Cheap path: xAI x_search (batched 10 handles/call, posts verified via X syndication).
            t = {"method": "x_grok", "endpoint": handle}
            if not settings().xai_api_key:
                return self._row(src, [t], "needs_credential",
                                 "X via xAI x_search (batched, verified); set XAI_API_KEY", auth="XAI_API_KEY")
            return self._row(src, [t], "resolved", "X via xAI x_search, batched 10 handles/call")
        elif ch == "Reddit":
            sub = (src.url or src.name).rstrip("/").rsplit("/", 1)[-1].removeprefix("r/")
            candidates.append({"method": "rss", "endpoint": f"https://www.reddit.com/r/{sub}/top/.rss?t=day", "params": {"kind": "post"}})
        elif ch == "Podcasts":
            t = await self.podcast(src, spec.get("itunes"))
            if t:
                candidates.append(t)
        elif ch == "YouTube":
            for u in spec.get("urls") or sheet_urls(src.url) or [""]:
                if (t := await self.youtube(u, spec.get("params", {}), src.name)) is not None:
                    candidates.append(t)
        elif src.id in TICKERS:
            ciks = await self.sec_ciks(TICKERS[src.id])
            missing = sorted(set(TICKERS[src.id]) - set(ciks))
            if missing:
                notes.append(f"no SEC CIK for {', '.join(missing)} (foreign/non-SEC filer)")
            candidates.append({"method": "edgar", "params": {"ciks": ciks, "fetch_documents": True}})
        elif ch == "Medium" and not src.url:
            for guess in _medium_usernames(src.name):
                if await is_live_feed(self.c, f"https://medium.com/feed/@{guess}"):
                    candidates.append({"method": "rss", "endpoint": f"https://medium.com/feed/@{guess}"})
                    break
            else:
                return self._row(src, [], "manual", "Medium author surfaced by tag RSS; username unknown, covered by the tag feeds")

        # Curated explicit targets.
        for t in spec.get("targets", []):
            t = {**t, "params": dict(t.get("params", {}))}
            p = t["params"]
            if "venue_search" in p:
                vid = await self.openalex_venue(p.pop("venue_search"))
                if not vid:
                    notes.append("OpenAlex venue not found")
                    continue
                p["filter"] = f"primary_location.source.id:{vid}"
            if "funds" in p:
                p["ciks"] = await self.fund_ciks(p.pop("funds"))
            candidates.append(t)

        # Discovery on URLs (curated urls replace sheet urls), unless a channel rule already covered it.
        if ch not in ("X", "Reddit", "Podcasts", "YouTube") and src.id not in TICKERS:
            urls = spec.get("urls") if "urls" in spec else ([] if spec.get("targets") else sheet_urls(src.url))
            for u in urls:
                t = await self.discover_url(u)
                if t:
                    candidates.append(t)
                else:
                    notes.append(f"no feed/links at {u}")

        if not candidates:
            if ch not in ("X", "Medium", "LinkedIn", "Reddit", "YouTube", "Podcasts") and (
                    fb := await self.google_news_fallback(src, spec)) is not None:
                return self._row(src, [fb[0]], status_override or "fallback",
                                 "; ".join(notes + ["headlines via Google News site query"]), auth=auth, probe_notes=[fb[1]])
            st = status_override or "dead"
            return self._row(src, [], st, "; ".join(notes) or "no URL and no curated access point", auth=auth)

        live, failed = [], []
        for t in _dedupe(candidates):
            ok, note = await self.probe(t, src.name)
            (live if ok else failed).append((t, note))
        for t, note in failed:
            notes.append(f"{t['method']} {t.get('endpoint') or ''} failed: {note}")
        if not live and ch not in ("X", "Medium", "LinkedIn", "Reddit", "YouTube", "Podcasts"):
            fb = await self.google_news_fallback(src, spec)
            if fb is not None:
                live.append(fb)
                notes.append("site blocks direct fetch or has no feed: headlines via Google News site query")
                status_override = status_override or "fallback"
        if status_override:
            status = status_override
        elif not live:
            status = "dead"
        else:
            status = "partial" if failed else "resolved"
        return self._row(src, [t for t, _ in live], status, "; ".join(notes) or None, auth=auth,
                         probe_notes=[n for _, n in live])

    @staticmethod
    def _row(src, targets, status, note, auth=None, probe_notes=None) -> dict[str, Any]:
        return {"id": src.id, "targets": targets, "status": status, "note": note, "auth": auth, "probe": probe_notes or []}


def _dedupe(ts: list[dict]) -> list[dict]:
    seen, out = set(), []
    for t in ts:
        key = (t["method"], t.get("endpoint"), repr(sorted(t.get("params", {}).items())))
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def _same_show(a: str, b: str) -> bool:
    norm = lambda s: set(re.findall(r"[a-z0-9]+", s.lower())) - {"the", "with", "podcast", "a", "of"}
    x, y = norm(a), norm(b)
    return bool(x) and len(x & y) >= max(1, min(len(x), 2))


def _medium_usernames(name: str) -> list[str]:
    base = re.sub(r"[^a-z0-9.]", "", name.lower())
    return list(dict.fromkeys([base, base.replace(".", ""), re.sub(r"[^a-z0-9]", "", name.lower())]))


async def run(where: str | None, channel: str | None, only_unresolved: bool, ids: list[str] | None,
              timeout: int = 180) -> list[dict]:
    async with session() as s:
        q = select(Source)
        if channel:
            q = q.where(Source.channel == channel)
        if only_unresolved:
            q = q.where(Source.resolve_status.in_(["unresolved", "dead", "partial"]))
        if ids:
            q = q.where(Source.id.in_(ids))
        sources = list((await s.scalars(q.order_by(Source.channel, Source.id))).all())
    log.info("resolving %s sources", len(sources))
    sem = asyncio.Semaphore(settings().fetch_concurrency)
    results: list[dict] = []
    async with http_client() as client:
        r = Resolver(client)

        async def one(src: Source) -> None:
            async with sem:
                try:
                    row = await asyncio.wait_for(r.resolve(src), timeout=timeout)
                except Exception as exc:  # one bad site never stops the run
                    row = Resolver._row(src, [], "dead", f"resolver error {type(exc).__name__}: {exc}")
                row["channel"], row["name"] = src.channel, src.name
                results.append(row)
                await _save(row)

        await asyncio.gather(*(one(s) for s in sources))
    return results


async def _save(row: dict) -> None:
    async with session() as s:
        src = await s.get(Source, row["id"])
        targets = row["targets"]
        src.params = {"targets": targets}
        src.access_method = (targets[0]["method"] if len(targets) == 1 else "multi") if targets else None
        src.endpoint = targets[0].get("endpoint") if targets else None
        src.resolve_status = row["status"]
        src.resolve_note = row["note"]
        src.auth = row["auth"]
        src.resolved_at = utcnow()
        await s.commit()


def write_report(results: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_id", "channel", "name", "status", "methods", "endpoints", "probe", "auth", "note"])
        for r in sorted(results, key=lambda r: (r["channel"], r["id"])):
            w.writerow([r["id"], r["channel"], r["name"], r["status"],
                        " | ".join(t["method"] for t in r["targets"]),
                        " | ".join(t.get("endpoint") or "" for t in r["targets"]),
                        " | ".join(r.get("probe", [])), r["auth"] or "", r["note"] or ""])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--channel")
    ap.add_argument("--unresolved", action="store_true")
    ap.add_argument("--id", action="append")
    ap.add_argument("--report", type=Path, default=Path("data/resolution-report.csv"))
    ap.add_argument("--timeout", type=int, default=180, help="seconds per source")
    a = ap.parse_args()
    results = asyncio.run(run(None, a.channel, a.unresolved, a.id, a.timeout))
    write_report(results, a.report)
    by = Counter(r["status"] for r in results)
    log.info("status: %s", dict(by))
    for ch in sorted({r["channel"] for r in results}):
        c = Counter(r["status"] for r in results if r["channel"] == ch)
        log.info("  %-28s %s", ch, dict(c))


if __name__ == "__main__":
    main()

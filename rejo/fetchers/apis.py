"""Keyless (or optionally keyed) JSON APIs: news, papers, markets, filings, telemetry.

Each class is one access method. `target.params` carries the per-source
configuration the resolver wrote (queries, tickers, slugs, packages ...).
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from rejo.config import settings
from rejo.fetchers.base import FetchError, NeedsCredential, RawItem, Target, clean_text, get, html_to_text, parse_date, utcnow


# --------------------------------------------------------------------------- news / social
class HackerNewsFetcher:
    """Front-page stories via Algolia; params.queries narrows to tracked topics, params.min_points."""

    method = "hn"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        since = int(target.since.timestamp())
        min_points = target.params.get("min_points", 100)
        queries = target.params.get("queries") or [""]
        out: dict[str, RawItem] = {}
        for q in queries:
            url = ("https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=100"
                   f"&numericFilters=created_at_i>{since},points>{min_points}&query={quote(q)}")
            data = (await get(client, url)).json()
            for h in data.get("hits", []):
                hn = f"https://news.ycombinator.com/item?id={h['objectID']}"
                # The live points count is kept out of the body: it would change the item every run.
                out[h["objectID"]] = RawItem(
                    external_id=h["objectID"], title=clean_text(h.get("title")), url=h.get("url") or hn,
                    published_at=datetime.fromtimestamp(h["created_at_i"], timezone.utc),
                    body=html_to_text(h.get("story_text") or ""), author=h.get("author"), kind="post",
                    meta={"hn_url": hn, "points_at_fetch": h.get("points"), "comments": h.get("num_comments")},
                )
        return list(out.values())


class XFetcher:
    """X API v2 user timelines. endpoint = handle. Needs X_BEARER_TOKEN (paid tier)."""

    method = "x"
    _ids: dict[str, str] = {}

    async def fetch(self, client, target: Target) -> list[RawItem]:
        token = settings().x_bearer_token
        if not token:
            raise NeedsCredential("X_BEARER_TOKEN")
        h = {"Authorization": f"Bearer {token}"}
        handle = (target.endpoint or "").lstrip("@")
        uid = self._ids.get(handle)
        if uid is None:
            r = await get(client, f"https://api.x.com/2/users/by/username/{handle}", headers=h)
            uid = self._ids[handle] = r.json()["data"]["id"]
        start = target.since.strftime("%Y-%m-%dT%H:%M:%SZ")
        url = (f"https://api.x.com/2/users/{uid}/tweets?max_results=100&start_time={start}"
               "&exclude=retweets&tweet.fields=created_at,public_metrics,note_tweet,entities")
        data = (await get(client, url, headers=h)).json()
        items = []
        for t in data.get("data", []):
            text = (t.get("note_tweet") or {}).get("text") or t.get("text", "")
            items.append(RawItem(
                external_id=t["id"], title=clean_text(text)[:140], body=text,
                url=f"https://x.com/{handle}/status/{t['id']}", published_at=parse_date(t["created_at"]) or utcnow(),
                author=f"@{handle}", kind="post",
                meta={"metrics": t.get("public_metrics"),
                      "links": [u.get("expanded_url") for u in (t.get("entities") or {}).get("urls", [])]},
            ))
        return items


# --------------------------------------------------------------------------- papers
class ArxivFetcher:
    """arXiv export API. params.categories (cs.AI ...) and/or params.queries."""

    method = "arxiv"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        import xml.etree.ElementTree as ET

        ns = {"a": "http://www.w3.org/2005/Atom"}
        cats = target.params.get("categories", ["cs.AI", "cs.LG", "cs.CL", "cs.AR", "cs.DC"])
        clauses = [f"cat:{c}" for c in cats]
        query = "(" + " OR ".join(clauses) + ")"
        if target.params.get("queries"):
            query += " AND (" + " OR ".join(f'all:"{q}"' for q in target.params["queries"]) + ")"
        start = target.since.strftime("%Y%m%d%H%M")
        end = utcnow().strftime("%Y%m%d%H%M")
        query += f" AND submittedDate:[{start} TO {end}]"
        url = ("https://export.arxiv.org/api/query?sortBy=submittedDate&sortOrder=descending"
               f"&max_results={target.params.get('max_results', 200)}&search_query={quote(query)}")
        root = ET.fromstring((await get(client, url)).content)
        items = []
        for e in root.findall("a:entry", ns):
            link = e.findtext("a:id", default="", namespaces=ns)
            items.append(RawItem(
                external_id=link.rsplit("/", 1)[-1], title=clean_text(e.findtext("a:title", "", ns)),
                body=clean_text(e.findtext("a:summary", "", ns)), url=link, kind="paper",
                published_at=parse_date(e.findtext("a:published", "", ns)) or utcnow(),
                author=", ".join(a.findtext("a:name", "", ns) for a in e.findall("a:author", ns))[:300],
                meta={"categories": [c.get("term") for c in e.findall("a:category", ns)]},
            ))
        return items


class OpenAlexFetcher:
    """OpenAlex works. params.filter (raw OpenAlex filter, e.g. primary_location.source.id:S123)
    and/or params.search. Covers journals (PubMed titles), proceedings and conferences."""

    method = "openalex"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        f = [f"from_publication_date:{target.since.date().isoformat()}"]
        if target.params.get("filter"):
            f.append(target.params["filter"])
        url = f"https://api.openalex.org/works?per-page=100&sort=publication_date:desc&filter={','.join(f)}&mailto=dogukangundogan5@gmail.com"
        if target.params.get("search"):
            url += f"&search={quote(target.params['search'])}"
        data = (await get(client, url)).json()
        items = []
        for w in data.get("results", []):
            abstract = _openalex_abstract(w.get("abstract_inverted_index"))
            items.append(RawItem(
                external_id=w["id"], title=clean_text(w.get("display_name")), body=abstract,
                url=w.get("doi") or w["id"], kind="paper",
                published_at=parse_date(w.get("publication_date")) or utcnow(),
                author=", ".join(a["author"]["display_name"] for a in w.get("authorships", [])[:8]),
                meta={"venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                      "cited_by": w.get("cited_by_count")},
            ))
        return [i for i in items if i.title]


def _openalex_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = {p: w for w, ps in inv.items() for p in ps}
    return " ".join(pos[i] for i in sorted(pos))


# --------------------------------------------------------------------------- markets
class PolymarketFetcher:
    """Gamma API. params.slugs (event slugs) or params.tag (e.g. 'ai'). One snapshot item per market per day."""

    method = "polymarket"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        events = []
        for slug in target.params.get("slugs", []):
            events += (await get(client, f"https://gamma-api.polymarket.com/events?slug={slug}")).json()
        if target.params.get("tag"):
            events += (await get(client, "https://gamma-api.polymarket.com/events?closed=false&limit=50"
                                         f"&order=volume24hr&ascending=false&tag_slug={target.params['tag']}")).json()
        return _market_snapshots(
            ((ev, m) for ev in events for m in ev.get("markets", []) if not m.get("closed")),
            title=lambda ev, m: m.get("question") or ev.get("title"),
            price=lambda m: _first_price(m.get("outcomePrices")),
            url=lambda ev, m: f"https://polymarket.com/event/{ev.get('slug')}",
            mid=lambda m: str(m.get("id")),
            extra=lambda m: {"volume": m.get("volume"), "liquidity": m.get("liquidity"), "end": m.get("endDate")},
            venue="Polymarket", state=target.state,
        )


def _first_price(raw) -> float | None:
    try:
        vals = json.loads(raw) if isinstance(raw, str) else raw
        return float(vals[0])
    except (TypeError, ValueError, IndexError):
        return None


class KalshiFetcher:
    """Kalshi public market data. params.series (series tickers)."""

    method = "kalshi"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        pairs = []
        for series in target.params.get("series", []):
            data = (await get(client, "https://api.elections.kalshi.com/trade-api/v2/markets"
                                      f"?series_ticker={series}&status=open&limit=200")).json()
            pairs += [({"series": series}, m) for m in data.get("markets", [])]
        return _market_snapshots(
            pairs,
            title=lambda ev, m: " ".join(x for x in (m.get("title"), m.get("subtitle") or m.get("yes_sub_title")) if x),
            price=lambda m: _kalshi_price(m),
            url=lambda ev, m: f"https://kalshi.com/markets/{ev['series'].lower()}",
            mid=lambda m: m.get("ticker"),
            extra=lambda m: {"volume": m.get("volume"), "open_interest": m.get("open_interest"), "close": m.get("close_time")},
            venue="Kalshi", state=target.state,
        )


def _kalshi_price(m: dict) -> float | None:
    for k in ("last_price_dollars", "yes_bid_dollars"):
        try:
            if m.get(k) not in (None, ""):
                return float(m[k])
        except ValueError:
            pass
    return m["last_price"] / 100 if isinstance(m.get("last_price"), (int, float)) else None


MOVE = 0.05   # a market is news again intraday only when it moves at least 5 points


def _market_snapshots(pairs, *, title, price, url, mid, extra, venue, state: dict | None = None) -> list[RawItem]:
    """Markets are state, not articles: one item per market per UTC day carries the probability, plus one more
    whenever it moves MOVE or more since the last item (polled every few minutes, so moves arrive within minutes)."""
    day = utcnow().date().isoformat()
    last = (state if state is not None else {}).setdefault("markets", {})
    items = []
    for ev, m in pairs:
        p = price(m)
        if p is None:
            continue
        key = str(mid(m))
        prev = last.get(key)
        if prev and prev[1] == day and abs(p - prev[0]) < MOVE:
            continue
        last[key] = [p, day]
        t = clean_text(title(ev, m))
        items.append(RawItem(
            external_id=f"{mid(m)}@{day}", title=f"{t} — {venue} {p:.0%} ({day})",
            body=f"{venue} market '{t}' trades at {p:.1%} implied probability on {day}.",
            url=url(ev, m), published_at=utcnow(), kind="market",
            meta={"venue": venue, "market_id": mid(m), "prob": p, "day": day, **extra(m)},
        ))
    return items


# --------------------------------------------------------------------------- filings
_FORMS = {"10-K", "10-Q", "8-K", "20-F", "6-K", "40-F", "S-1", "424B4", "DEF 14A", "13F-HR", "SC 13D", "SC 13G"}


class EdgarFetcher:
    """SEC EDGAR submissions per CIK. params.ciks: {ticker: cik}. Filing index items; the
    filings package (ported later from dragonfly) parses sections with locators."""

    method = "edgar"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        h = {"User-Agent": settings().sec_user_agent}
        forms = set(target.params.get("forms") or _FORMS)
        items: list[RawItem] = []
        for ticker, cik in target.params.get("ciks", {}).items():
            data = (await get(client, f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=h)).json()
            rec = data.get("filings", {}).get("recent", {})
            for i, form in enumerate(rec.get("form", [])):
                # The acceptance time, not the date: a date is midnight, and same-day filings would fall out of the window.
                filed = parse_date((rec.get("acceptanceDateTime") or rec["filingDate"])[i]) or parse_date(rec["filingDate"][i])
                if form not in forms or filed is None or filed < target.since:
                    continue
                acc = rec["accessionNumber"][i].replace("-", "")
                doc = rec["primaryDocument"][i]
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{doc}"
                desc = rec.get("primaryDocDescription", [""] * (i + 1))[i] or form
                items.append(RawItem(
                    external_id=rec["accessionNumber"][i], title=f"{data.get('name')} ({ticker}) {form}: {desc}",
                    url=url, published_at=filed, kind="filing",
                    body=f"{data.get('name')} filed {form} on {rec['filingDate'][i]}. Items: {rec.get('items', [''] * (i + 1))[i]}",
                    meta={"ticker": ticker, "cik": cik, "form": form, "accession": rec["accessionNumber"][i],
                          "items": [x for x in (rec.get("items", [""] * (i + 1))[i] or "").split(",") if x],
                          "report_date": rec.get("reportDate", [None] * (i + 1))[i]},
                ))
            await asyncio.sleep(0.15)  # SEC fair-access: <10 req/s
        if target.params.get("fetch_documents"):
            await _fill_bodies(client, items, h)
        return items


async def _fill_bodies(client, items: list[RawItem], headers: dict) -> None:
    """Pull the primary document text for 8-K/6-K style short filings (long 10-Ks go to the filings parser)."""
    for it in items:
        if it.meta.get("form") not in ("8-K", "6-K"):
            continue
        try:
            r = await get(client, it.url, headers=headers)
            it.body = html_to_text(r.text)[:60000]
        except FetchError:
            pass
        await asyncio.sleep(0.15)


_CIKS: tuple[float, dict[int, str]] = (0.0, {})


async def covered_ciks() -> dict[int, str]:
    """CIK -> ticker for every company rejo covers (cached for an hour)."""
    import time

    global _CIKS
    if time.monotonic() - _CIKS[0] < 3600 and _CIKS[1]:
        return _CIKS[1]
    from sqlalchemy import select

    from rejo.db import Entity, session

    async with session() as s:
        rows = (await s.execute(select(Entity.cik, Entity.ticker).where(Entity.cik.is_not(None), Entity.in_universe.is_(True)))).all()
    out = {}
    for cik, tk in rows:
        try:
            out[int(cik)] = tk or ""
        except (TypeError, ValueError):
            continue
    _CIKS = (time.monotonic(), out)
    return out


_CURRENT = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=&company=&dateb=&owner=include&start={start}&count=100&output=atom"
_ATOM = "{http://www.w3.org/2005/Atom}"
_LIVE_FORMS = {"8-K", "8-K/A", "6-K", "10-Q", "10-K", "20-F", "40-F", "S-1", "424B4", "SC 13D", "SC 13G", "SC 13D/A",
               "SC 13G/A", "DEF 14A"}


class EdgarCurrentFetcher:
    """SEC "latest filings" (every filer, newest first, about a minute behind EDGAR), kept to the companies rejo covers.
    Pages back until it reaches the newest filing it saw last time. 8-K / 6-K bring their main document and EX-99
    press release text so the extractor has the substance, not just the form name. params.forms overrides."""

    method = "edgar_current"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        import xml.etree.ElementTree as ET

        h = {"User-Agent": settings().sec_user_agent}
        forms = set(target.params.get("forms") or _LIVE_FORMS)
        ours = await covered_ciks()
        seen_until = parse_date(target.state.get("edgar_newest")) or target.since
        newest = seen_until
        items: dict[str, RawItem] = {}
        for page in range(int(target.params.get("max_pages", 5))):
            root = ET.fromstring((await get(client, _CURRENT.format(start=page * 100), headers=h)).content)
            entries = root.findall(f"{_ATOM}entry")
            done = not entries
            for e in entries:
                upd = parse_date(e.findtext(f"{_ATOM}updated"))
                if upd is None or upd <= seen_until:
                    done = True
                    continue
                newest = max(newest, upd)
                title = e.findtext(f"{_ATOM}title") or ""
                cat = e.find(f"{_ATOM}category")
                form = cat.get("term") if cat is not None else title.split(" - ", 1)[0]
                link = e.find(f"{_ATOM}link").get("href")
                try:
                    cik = int(link.split("/data/")[1].split("/")[0])
                except (IndexError, ValueError):
                    continue
                if form not in forms or cik not in ours:
                    continue
                acc = (e.findtext(f"{_ATOM}id") or "").rsplit("=", 1)[-1]
                name = title.split(" - ", 1)[-1].rsplit(" (", 2)[0]
                summary = html_to_text(e.findtext(f"{_ATOM}summary") or "")
                items[acc] = RawItem(
                    external_id=acc, title=f"{name} ({ours[cik] or cik}) {form}", url=link, published_at=upd,
                    kind="filing", body=f"{name} filed {form}. {summary}",
                    meta={"ticker": ours[cik], "cik": cik, "form": form, "accession": acc, "live": True,
                          "items": re.findall(r"Item (\d\.\d\d)", summary)})
            if done:
                break
        target.state["edgar_newest"] = newest.isoformat()
        for it in items.values():
            if it.meta["form"] in ("8-K", "8-K/A", "6-K"):
                await _filing_text(client, it, h)
        return list(items.values())


_XBRL_PAGE = re.compile(r"r\d+\.html?$")                     # R1.htm: XBRL viewer pages
_EXHIBIT = re.compile(r"ex(hibit)?[-_.]?\d{1,4}(?!\d)")       # a-ex991.htm, dex101.htm; not exc-20261101.htm or fedex20261101.htm


async def _filing_text(client, it: RawItem, headers: dict) -> None:
    """Main document plus EX-99 exhibits (earnings releases live there) from the filing's index.json."""
    base = it.url.rsplit("/", 1)[0]
    try:
        files = (await get(client, f"{base}/index.json", headers=headers)).json()["directory"]["item"]
    except (FetchError, KeyError, ValueError):
        return
    docs = [f["name"] for f in files if f["name"].lower().endswith((".htm", ".html", ".txt"))
            and "index" not in f["name"].lower() and not _XBRL_PAGE.match(f["name"].lower())]
    main = [d for d in docs if not _EXHIBIT.search(d.lower())][:1]
    ex99 = [d for d in docs if "ex99" in d.lower().replace("-", "").replace("_", "")][:2]
    parts = []
    for d in main + ex99:
        try:
            parts.append(html_to_text((await get(client, f"{base}/{d}", headers=headers)).text))
        except FetchError:
            continue
    if parts:
        it.body = (it.body + "\n\n" + "\n\n".join(parts))[:60000]


class EdgarFullTextFetcher:
    """EDGAR full-text search (efts). params.queries (phrases), params.forms."""

    method = "edgar_fts"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        h = {"User-Agent": settings().sec_user_agent}
        forms = ",".join(target.params.get("forms", ["8-K", "10-K", "10-Q", "6-K", "20-F"]))
        start, end = target.since.date().isoformat(), utcnow().date().isoformat()
        items: dict[str, RawItem] = {}
        for q in target.params.get("queries", []):
            url = (f"https://efts.sec.gov/LATEST/search-index?q={quote(chr(34) + q + chr(34))}&forms={forms}"
                   f"&dateRange=custom&startdt={start}&enddt={end}")
            for hit in (await get(client, url, headers=h)).json().get("hits", {}).get("hits", []):
                s = hit["_source"]
                adsh, fname = hit["_id"].split(":", 1)
                cik = int(s["ciks"][0])
                link = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}"
                items[hit["_id"]] = RawItem(
                    external_id=hit["_id"], title=f"{s['display_names'][0]} {s['form']} mentions \"{q}\"",
                    url=link, published_at=parse_date(s["file_date"]) or utcnow(), kind="filing",
                    body=f"{s['display_names'][0]} filed {s['form']} ({s.get('file_description') or s.get('file_type')}) "
                         f"on {s['file_date']} containing \"{q}\".",
                    meta={"form": s["form"], "query": q, "cik": cik, "needs_document": True},
                )
            await asyncio.sleep(0.2)
        return list(items.values())


class FederalRegisterFetcher:
    """federalregister.gov documents. params.terms, params.agencies."""

    method = "federalregister"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        q = [f"conditions[publication_date][gte]={target.since.date().isoformat()}", "per_page=100", "order=newest"]
        for t in target.params.get("terms", []):
            q.append(f"conditions[term]={quote(t)}")
        for a in target.params.get("agencies", []):
            q.append(f"conditions[agencies][]={quote(a)}")
        data = (await get(client, "https://www.federalregister.gov/api/v1/documents.json?" + "&".join(q))).json()
        return [RawItem(
            external_id=d["document_number"], title=clean_text(d["title"]), url=d["html_url"],
            body=clean_text(d.get("abstract") or ""), published_at=parse_date(d["publication_date"]) or utcnow(),
            author=", ".join(a.get("name", "") for a in d.get("agencies", [])), kind="regulation",
            meta={"type": d.get("type"), "pdf": d.get("pdf_url")},
        ) for d in data.get("results", [])]


# --------------------------------------------------------------------------- telemetry datasets
class HuggingFaceFetcher:
    """Trending models (and params.authors' newest models) as daily snapshot items."""

    method = "huggingface"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        day = utcnow().date().isoformat()
        rows = (await get(client, "https://huggingface.co/api/models?sort=trendingScore&limit=30")).json()
        lines = [f"{i + 1}. {m['id']} — trending {m.get('trendingScore')}, downloads {m.get('downloads')}, likes {m.get('likes')}"
                 for i, m in enumerate(rows)]
        items = [RawItem(external_id=f"hf-trending@{day}", title=f"Hugging Face trending models ({day})",
                         body="\n".join(lines), url="https://huggingface.co/models?sort=trending",
                         published_at=utcnow(), kind="dataset", meta={"rows": rows[:30]}, hash_body=True)]
        for author in target.params.get("authors", []):
            for m in (await get(client, f"https://huggingface.co/api/models?author={author}&sort=createdAt&limit=10")).json():
                created = parse_date(m.get("createdAt"))
                if created and created >= target.since:
                    items.append(RawItem(external_id=m["id"], title=f"New model on Hugging Face: {m['id']}",
                                         body=f"{author} published {m['id']} (tags: {', '.join(m.get('tags', [])[:12])}).",
                                         url=f"https://huggingface.co/{m['id']}", published_at=created, kind="release"))
        return items


class OpenRouterFetcher:
    """OpenRouter model catalogue: new models and their prices since the window."""

    method = "openrouter"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        data = (await get(client, "https://openrouter.ai/api/v1/models")).json().get("data", [])
        items = []
        for m in data:
            created = datetime.fromtimestamp(m.get("created", 0), timezone.utc)
            if created < target.since:
                continue
            p = m.get("pricing") or {}
            items.append(RawItem(
                external_id=m["id"], title=f"OpenRouter lists {m.get('name')}", url=f"https://openrouter.ai/{m['id']}",
                body=(f"{m.get('name')} ({m['id']}) added to OpenRouter. Context {m.get('context_length')} tokens. "
                      f"Prompt ${p.get('prompt')}/token, completion ${p.get('completion')}/token. {m.get('description', '')}"),
                published_at=created, kind="release", meta={"pricing": p, "context_length": m.get("context_length")},
            ))
        return items


class PackageStatsFetcher:
    """Daily download snapshots for params.pypi and params.npm package lists."""

    method = "pkgstats"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        day = utcnow().date().isoformat()
        lines = []
        for pkg in target.params.get("pypi", []):
            try:
                d = (await get(client, f"https://pypistats.org/api/packages/{pkg}/recent")).json()["data"]
                lines.append(f"PyPI {pkg}: {d['last_day']:,}/day, {d['last_week']:,}/week, {d['last_month']:,}/month")
            except (FetchError, KeyError):
                lines.append(f"PyPI {pkg}: unavailable")
            await asyncio.sleep(1.0)  # pypistats rate limit
        for pkg in target.params.get("npm", []):
            try:
                d = (await get(client, f"https://api.npmjs.org/downloads/point/last-week/{pkg}")).json()
                lines.append(f"npm {pkg}: {d['downloads']:,}/week")
            except (FetchError, KeyError):
                lines.append(f"npm {pkg}: unavailable")
        return [RawItem(external_id=f"pkgstats@{day}", title=f"Package download stats ({day})", body="\n".join(lines),
                        url="https://pypistats.org", published_at=utcnow(), kind="dataset", hash_body=True)]

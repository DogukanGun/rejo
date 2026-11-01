"""Constituents -> entities. Idempotent: matches existing entities by ticker, then by alias, before creating.

Aliases: the index name, the name without legal suffixes, local-language names, the ticker (only when it cannot be
mistaken for an English word: "LOW", "KEY", "ALL" would otherwise swallow ordinary text)."""

from __future__ import annotations

import asyncio
import io
import logging
import re

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import Entity, EntityAlias, session
from rejo.evidence.entities import merge, normalise
from rejo.universe.international import INTERNATIONAL
from rejo.universe.local import LOCAL_NAME

log = logging.getLogger("rejo.universe")
SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
TICKER_STOP = {"low", "key", "all", "now", "see", "are", "one", "big", "well", "cost", "main", "ever", "true", "play", "free",
               "post", "pay", "peak", "tech", "ice", "ups", "fast", "glw", "cat", "ma", "on", "it", "dd", "el", "hd", "bk", "mo",
               "ko", "pm", "gm", "ge", "t", "f", "c", "a", "o", "d", "k", "l", "v", "j", "ed", "es", "re", "go", "hal", "ben",
               "tap", "hum", "dg", "wm", "ms", "gs", "nee", "mmm", "pnr", "lin", "nue", "ste", "tsn", "tt", "uri", "zts"}
_CLEAN = re.compile(r"\s*\((the|class [a-z])\)|,?\s+((and|&)\s+(co\.?|company)|inc\.?|incorporated|corp\.?|corporation|co\.?|company|ltd\.?|plc|n\.v\.|s\.a\.|ag|se|holdings?|group)\s*$", re.I)


def clean_name(n: str) -> str:
    n = re.sub(r"^the\s+", "", n.strip(), flags=re.I)
    prev = None
    while prev != n:
        prev, n = n, _CLEAN.sub("", n).strip(" ,.")
    return n


async def sp500() -> list[dict]:
    import pandas as pd

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
        html = (await c.get(SP500_URL, headers={"User-Agent": settings().sec_user_agent})).text
    t = pd.read_html(io.StringIO(html), flavor="lxml")[0]
    out = []
    for _, r in t.iterrows():
        tk = str(r["Symbol"]).strip().replace(".", "-")  # BRK.B -> BRK-B (yfinance)
        out.append({"ticker": tk, "name": str(r["Security"]).strip(), "sector": r["GICS Sector"], "sub_industry": r["GICS Sub-Industry"],
                    "cik": str(int(r["CIK"])) if str(r["CIK"]).isdigit() else None, "country": "United States",
                    "indices": ["S&P 500"], "aliases": []})
    return out


def international() -> list[dict]:
    return [{"ticker": tk, "name": name, "sector": sec, "sub_industry": sub, "cik": None, "country": country,
             "indices": ["International"], "aliases": aliases + ([LOCAL_NAME[tk]] if tk in LOCAL_NAME else []),
             "local_name": LOCAL_NAME.get(tk)}
            for tk, name, sec, sub, country, aliases in INTERNATIONAL]


# How the press actually names the largest companies, where the index name differs.
PRESS_NAMES: dict[str, list[str]] = {
    "JPM": ["jp morgan", "jpmorgan", "j.p. morgan", "jpmorgan chase"], "LLY": ["eli lilly", "lilly"],
    "GOOGL": ["google", "alphabet"], "GOOG": ["google", "alphabet"], "META": ["facebook", "meta platforms", "meta"],
    "BRK-B": ["berkshire", "berkshire hathaway"], "UNH": ["unitedhealth"], "PG": ["p&g", "procter & gamble"],
    "JNJ": ["j&j", "johnson & johnson"], "XOM": ["exxon", "exxonmobil"], "CVX": ["chevron"], "BAC": ["bank of america", "bofa"],
    "WFC": ["wells fargo"], "GS": ["goldman sachs", "goldman"], "MS": ["morgan stanley"], "KO": ["coca-cola", "coke"],
    "PEP": ["pepsico", "pepsi"], "WMT": ["walmart"], "COST": ["costco"], "HD": ["home depot"], "DIS": ["disney"],
    "MRK": ["merck"], "PFE": ["pfizer"], "ABBV": ["abbvie"], "AMZN": ["amazon", "aws"], "MSFT": ["microsoft", "azure"],
    "AAPL": ["apple"], "NVDA": ["nvidia"], "TSLA": ["tesla"], "AVGO": ["broadcom"], "ORCL": ["oracle"], "CRM": ["salesforce"],
    "GE": ["ge aerospace", "general electric"], "GEV": ["ge vernova"], "CAT": ["caterpillar"], "BA": ["boeing"],
    "LMT": ["lockheed martin", "lockheed"], "RTX": ["raytheon", "rtx"], "NFLX": ["netflix"], "T": ["at&t"], "VZ": ["verizon"],
    "MA": ["mastercard"], "V": ["visa"], "AXP": ["american express", "amex"], "C": ["citigroup", "citi"],
    "UPS": ["united parcel service"], "FDX": ["fedex"], "NEE": ["nextera", "nextera energy"], "MCD": ["mcdonald's", "mcdonalds"],
}
_PAREN = re.compile(r"^(.+?)\s*\(([^)]+)\)$")


def aliases_for(row: dict) -> set[str]:
    names = {row["name"], clean_name(row["name"]), *row.get("aliases", []), *PRESS_NAMES.get(row["ticker"], [])}
    if (m := _PAREN.match(row["name"])) and not m.group(2).lower().startswith("class"):
        names.add(f"{m.group(2)} {m.group(1)}")  # "Lilly (Eli)" -> "Eli Lilly"
    out = {n.lower() for n in names if n} | {normalise(n) for n in names if n and normalise(n)}
    base = row["ticker"].split(".")[0].lower()
    if len(base) >= 3 and base not in TICKER_STOP and not base.isdigit():
        out.add(base)
    return {a for a in out if len(a) >= 2}


async def upsert(rows: list[dict]) -> dict:
    stats = {"rows": len(rows), "matched_ticker": 0, "matched_alias": 0, "created": 0}
    async with session() as s:
        alias = dict((await s.execute(select(EntityAlias.alias, EntityAlias.entity_id))).all())
        by_ticker = {e.ticker: e for e in (await s.scalars(select(Entity).where(Entity.ticker.is_not(None)))).all()}
        for r in rows:
            e = by_ticker.get(r["ticker"])
            if e is not None:
                stats["matched_ticker"] += 1
            else:
                eid = next((alias[a] for a in (r["name"].lower(), normalise(r["name"]), clean_name(r["name"]).lower(),
                                               normalise(clean_name(r["name"])), *(x.lower() for x in r.get("aliases", [])))
                            if a in alias), None)
                e = await s.get(Entity, eid) if eid else None
                if e is not None and e.ticker and e.ticker != r["ticker"]:
                    e = None  # an alias collision with another listed company: do not hijack it
                if e is not None:
                    stats["matched_alias"] += 1
                    e.ticker = r["ticker"]
                else:
                    e = Entity(kind="company", name=clean_name(r["name"]) or r["name"], ticker=r["ticker"])
                    s.add(e)
                    stats["created"] += 1
                await s.flush()
                by_ticker[r["ticker"]] = e
            e.kind = "company"
            e.sector, e.sub_industry, e.country, e.in_universe = r["sector"], r["sub_industry"], r["country"], True
            e.cik = e.cik or r.get("cik")
            meta = dict(e.meta or {})
            meta["indices"] = sorted(set(meta.get("indices", [])) | set(r["indices"]))
            if r.get("local_name"):
                meta["local_name"] = r["local_name"]
            e.meta = meta
            for a in aliases_for(r):
                other = alias.get(a)
                if other not in (None, e.id):
                    o = await s.get(Entity, other)
                    if o is None or o.ticker:
                        continue  # another listed company owns this alias: leave it
                    if a == r["ticker"].split(".")[0].lower() and not (o.kind in ("company", "org") and o.name.lower() == a):
                        continue  # a bare ticker ("AMP") may name something else; merge only an entity literally called that
                    # An extracted, unlisted duplicate of this company ("JPM", "Lilly"): fold it in.
                    await merge(s, o.id, e.id)
                    stats["merged"] = stats.get("merged", 0) + 1
                    alias = {k: (e.id if v == o.id else v) for k, v in alias.items()}
                await s.execute(insert(EntityAlias).values(alias=a, entity_id=e.id, rule="universe").on_conflict_do_nothing())
                alias[a] = e.id
        await s.commit()
    from rejo.industry import backfill

    stats["industries"] = await backfill.entities()
    return stats


async def build() -> dict:
    rows = await sp500()
    seen = {r["ticker"] for r in rows}
    rows += [r for r in international() if r["ticker"] not in seen]
    return await upsert(rows)


_FX: dict[str, float] = {}


def fx(cur: str) -> float:
    """USD per one unit of `cur` (market data); GBp (pence) handled."""
    import yfinance as yf

    if cur in _FX:
        return _FX[cur]
    base, scale = ("GBP", 0.01) if cur in ("GBX",) else (cur, 1.0)
    try:
        h = yf.Ticker(f"{base}USD=X").history(period="5d")
        rate = float(h["Close"].dropna().iloc[-1]) * scale
    except Exception:
        rate = float("nan")
    _FX[cur] = rate
    return rate


def _info(ticker: str) -> dict:
    import yfinance as yf

    try:
        i = yf.Ticker(ticker).info or {}
    except Exception as exc:
        return {"error": str(exc)[:200]}
    web = i.get("website") or ""
    dom = re.sub(r"^https?://(www\.)?", "", web).split("/")[0].lower() or None
    mc = i.get("marketCap")
    cur = i.get("currency") or "USD"
    cur = "GBX" if cur == "GBp" else cur.upper()  # London quotes in pence
    if mc and cur != "USD":  # local listings (.KS, .T, .TW) quote market cap in won, yen, NT$...
        mc = mc * fx(cur)
    return {"domain": dom, "market_cap": mc, "quote_currency": cur, "industry": i.get("industry"), "summary": (i.get("longBusinessSummary") or "")[:1200],
            "long_name": i.get("longName"), "employees": i.get("fullTimeEmployees"), "currency": i.get("financialCurrency"),
            "country": i.get("country")}


async def enrich(force: bool = False, concurrency: int = 4) -> dict:
    """Website domain, market cap, industry and business summary from market data (yfinance)."""
    async with session() as s:
        ents = (await s.scalars(select(Entity).where(Entity.in_universe.is_(True)))).all()
        todo = [(e.id, e.ticker) for e in ents if force or not e.domain or e.market_cap is None]
    sem = asyncio.Semaphore(concurrency)
    done = {"todo": len(todo), "ok": 0, "no_domain": 0}

    async def one(eid: int, tk: str) -> None:
        async with sem:
            info = await asyncio.to_thread(_info, tk)
        async with session() as s:
            e = await s.get(Entity, eid)
            if info.get("domain"):
                e.domain = info["domain"]
            else:
                done["no_domain"] += 1
            if info.get("market_cap"):
                e.market_cap = float(info["market_cap"])
            e.meta = {**(e.meta or {}), **{k: v for k, v in info.items() if k not in ("domain", "market_cap") and v}}
            await s.commit()
        done["ok"] += 1

    await asyncio.gather(*(one(i, t) for i, t in todo))
    return done


async def peers(top: int = 8) -> dict:
    """Competitor links between the largest companies of each GICS sub-industry (both directions, origin 'sector')."""
    from rejo.db import EntityLink

    async with session() as s:
        ents = (await s.scalars(select(Entity).where(Entity.in_universe.is_(True), Entity.sub_industry.is_not(None)))).all()
        groups: dict[str, list[Entity]] = {}
        for e in ents:
            groups.setdefault(e.sub_industry, []).append(e)
        n = 0
        for sub, es in groups.items():
            es = sorted(es, key=lambda e: -(e.market_cap or 0))[:top]
            for a in es:
                for b in es:
                    if a.id == b.id:
                        continue
                    r = await s.execute(insert(EntityLink).values(src=a.id, dst=b.id, kind="competitor_of", weight=0.5, origin="sector",
                                                                  note=sub).on_conflict_do_nothing())
                    n += r.rowcount or 0
        await s.commit()
    return {"sub_industries": len(groups), "links_added": n}

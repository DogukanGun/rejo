"""Poll each covered company's SEC submissions and turn new ownership filings and 8-K items into signals.

A company's own submissions list carries the filings *about* it (Form 4, 144, 13D) next to its own, so attribution starts
right; the issuer CIK inside the XML still decides. Every filing is processed once (signal_filings); a failed download is
not recorded, so the next run retries it."""

from __future__ import annotations

import asyncio
import logging
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

import httpx
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import Entity, InsiderTrade, Item, Officer, SignalFiling, session
from rejo.fetchers.base import FetchError, get, html_to_text, http_client, parse_date, utcnow
from rejo.signals import parse, publish, rules

log = logging.getLogger("rejo.signals")
OWNERSHIP = {"3", "4", "5", "3/A", "4/A", "5/A"}
STAKES = {"SCHEDULE 13D", "SCHEDULE 13G"}
ITEMS = ("5.02", "4.01", "4.02")
HISTORY_DAYS = 400    # trades the rules look back over (12-month median + a month)


@dataclass
class Company:
    entity_id: int
    cik: int
    name: str
    ticker: str | None
    sector: str | None


async def companies(only: list[str] | None = None) -> list[Company]:
    """One company per CIK: share classes (GOOGL/GOOG, FOXA/FOX) file once, so the first entity carries the signals."""
    async with session() as s:
        q = select(Entity).where(Entity.in_universe.is_(True), Entity.cik.is_not(None)).order_by(Entity.id)
        rows = (await s.scalars(q)).all()
    out: dict[int, Company] = {}
    for e in rows:
        if only and e.ticker not in only:
            continue
        try:
            out.setdefault(int(e.cik), Company(e.id, int(e.cik), e.name, e.ticker, e.sector))
        except ValueError:
            continue
    return list(out.values())


async def backfill_ciks() -> int:
    """US-listed names without a CIK get it from the SEC's ticker list. A dotted ticker is a foreign listing: skipped."""
    from rejo.quant import sec

    n = 0
    async with http_client() as c, session() as s:
        for e in (await s.scalars(select(Entity).where(Entity.in_universe.is_(True), Entity.cik.is_(None), Entity.country == "United States",
                                                       Entity.ticker.is_not(None), Entity.ticker.not_like("%.%")))).all():
            k = await sec.cik(c, e.ticker)
            if k:
                e.cik = str(k)
                n += 1
        await s.commit()
    return n


async def upsert_officer(s, entity_id: int, o: parse.Owner, day: date) -> int:
    st = insert(Officer).values(entity_id=entity_id, owner_cik=o.cik, name=o.name, role=o.role, is_officer=o.is_officer,
                                is_director=o.is_director, first_seen=day, last_seen=day)
    newer = st.excluded.last_seen >= Officer.last_seen   # an old filing must not bring back an old title
    return await s.scalar(st.on_conflict_do_update(constraint="uq_officer", set_={
        "name": case((newer, st.excluded.name), else_=Officer.name), "role": case((newer, st.excluded.role), else_=Officer.role),
        "is_officer": case((newer, st.excluded.is_officer), else_=Officer.is_officer),
        "is_director": case((newer, st.excluded.is_director), else_=Officer.is_director),
        "first_seen": func.least(Officer.first_seen, st.excluded.first_seen),
        "last_seen": func.greatest(Officer.last_seen, st.excluded.last_seen)}).returning(Officer.id))


async def store_ownership(s, entity_id: int, o: parse.Ownership, accession: str, filed: date, url: str) -> int:
    """Officers and trades of one filing. Returns the number of trade lines stored."""
    ids = {w.cik: await upsert_officer(s, entity_id, w, filed) for w in o.owners if w.cik}
    who = ids.get(o.owner.cik) if o.owner else None
    if o.form.endswith("/A") and o.trades and who:
        await _supersede(s, entity_id, who, o, accession, filed)
    for t in o.trades:
        await s.execute(insert(InsiderTrade).values(
            accession=accession, line=t.line, form=o.form, entity_id=entity_id, officer_id=who, day=t.day, filed=filed, code=t.code,
            acquired=t.acquired, shares=t.shares, price=t.price, value=t.value, held_after=o.held_after, plan_10b5_1=o.plan_10b5_1,
            url=url).on_conflict_do_nothing(constraint="uq_insider_trade"))
    return len(o.trades)


async def _supersede(s, entity_id: int, officer_id: int, o: parse.Ownership, accession: str, filed: date) -> None:
    """An amendment repeats some or all lines of the filing it corrects: those lines are retired, never counted twice.
    A line counts as repeated when it is identical, or when the amendment restates at least as many lines of that day and code."""
    q = [InsiderTrade.entity_id == entity_id, InsiderTrade.officer_id == officer_id, InsiderTrade.accession != accession,
         InsiderTrade.filed <= filed, InsiderTrade.superseded.is_(False), InsiderTrade.code != "144"]
    if o.original:
        q.append(InsiderTrade.filed == o.original)
    old = (await s.scalars(select(InsiderTrade).where(*q))).all()
    n_new = Counter((t.day, t.code) for t in o.trades)
    n_old = Counter((t.day, t.code) for t in old)
    same = {(t.day, t.code, t.shares, t.price) for t in o.trades}
    gone = [t.id for t in old if (t.day, t.code, t.shares, t.price) in same or 0 < n_old[(t.day, t.code)] <= n_new[(t.day, t.code)]]
    if gone:
        await s.execute(update(InsiderTrade).where(InsiderTrade.id.in_(gone)).values(superseded=True))


async def trades_of(s, entity_id: int, since: date) -> list[rules.T]:
    rows = (await s.execute(select(InsiderTrade, Officer).outerjoin(Officer, Officer.id == InsiderTrade.officer_id)
                            .where(InsiderTrade.entity_id == entity_id, InsiderTrade.filed >= since, InsiderTrade.superseded.is_(False))
                            .order_by(InsiderTrade.filed, InsiderTrade.accession, InsiderTrade.line))).all()
    return [rules.T(t.accession, t.filed, t.day, t.code, t.shares, t.value, t.held_after, t.plan_10b5_1, t.acquired, t.officer_id,
                    o.name if o else "An insider", o.role if o else "", bool(o and (o.is_officer or o.is_director)), t.url)
            for t, o in rows]


def _url(cik: int, accession: str, doc: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{doc}"


async def _get(client: httpx.AsyncClient, url: str) -> httpx.Response:
    return await get(client, url, headers={"User-Agent": settings().sec_user_agent})


async def sync_company(client: httpx.AsyncClient, c: Company, days: int) -> dict:
    """New filings of one company, published as they are found. A signal is stored before its filing is marked as done, so a
    crash in between repeats work (the dedupe key absorbs it) instead of losing the signal."""
    stats: Counter = Counter()
    n_new = 0
    rec = (await _get(client, f"https://data.sec.gov/submissions/CIK{c.cik:010d}.json")).json().get("filings", {}).get("recent", {})
    since = utcnow().date() - timedelta(days=days)
    async with session() as s:
        done = set((await s.scalars(select(SignalFiling.accession).where(SignalFiling.entity_id == c.entity_id,
                                                                          SignalFiling.filed >= since - timedelta(days=3)))).all())
    for i, form in enumerate(rec.get("form", [])):
        filed_at = parse_date(rec["filingDate"][i])
        if filed_at is None or filed_at.date() < since:
            continue
        acc, doc, filed = rec["accessionNumber"][i], rec["primaryDocument"][i], filed_at.date()
        codes = [x for x in (rec.get("items", [""] * (i + 1))[i] or "").split(",") if x in ITEMS] if form in ("8-K", "8-K/A") else []
        if acc in done or not (form in OWNERSHIP or form in STAKES or form == "144" or (codes and form == "8-K")):
            continue
        url = _url(c.cik, acc, doc)                     # the readable page, for people
        raw_url = _url(c.cik, acc, doc.split("/")[-1])  # the XML behind it
        status, found = "ok", []
        try:
            resp = await _get(client, raw_url)
            async with session() as s:
                try:
                    if form in OWNERSHIP:
                        o = parse.ownership(resp.content)
                        if o.issuer_cik == c.cik:       # the company may itself be the insider of another company
                            await store_ownership(s, c.entity_id, o, acc, filed, url)
                    elif form == "144":
                        p = parse.planned(resp.content)
                        if p and p.issuer_cik == c.cik and p.owner_cik:
                            who = await _planned_officer(s, c.entity_id, p, filed)
                            await s.execute(insert(InsiderTrade).values(
                                accession=acc, line=0, form="144", entity_id=c.entity_id, officer_id=who, day=p.day, filed=filed, code="144",
                                acquired=False, shares=p.shares, price=p.value / p.shares, value=p.value, plan_10b5_1=p.plan_10b5_1,
                                url=url).on_conflict_do_nothing(constraint="uq_insider_trade"))
                    elif form in STAKES:
                        sig = rules.stake_signal(c.entity_id, c.name, c.cik, c.sector, parse.stake(resp.content), filed, url, acc)
                        found = [sig] if sig else []
                    else:
                        body = html_to_text(resp.text)
                        item = await s.scalar(select(Item.id).where(Item.meta["accession"].astext == acc).order_by(Item.id).limit(1))
                        for code in codes:
                            sig = rules.item_signal(c.entity_id, c.name, code, parse.item_text(body, code), filed, url, acc)
                            if sig:
                                sig.meta["item_id"] = item
                                found.append(sig)
                except (ValueError, ET.ParseError) as exc:
                    log.warning("%s %s %s: %s", c.ticker, form, acc, exc)
                    await s.rollback()
                    status = "error"
                n_new += len(await publish.store(found))
                s.add(SignalFiling(accession=acc, entity_id=c.entity_id, form=form, filed=filed, status=status))
                await s.commit()
            stats[status] += 1
        except FetchError as exc:
            log.warning("%s %s: %s", c.ticker, acc, exc)
            stats["retry"] += 1
    # From the stored trades, not from this run's filings: whatever a crashed run stored is still evaluated.
    async with session() as s:
        recent = await s.scalar(select(InsiderTrade.id).where(InsiderTrade.entity_id == c.entity_id, InsiderTrade.filed >= since).limit(1))
        sigs = rules.insider_signals(c.entity_id, c.name, await trades_of(s, c.entity_id, utcnow().date() - timedelta(days=HISTORY_DAYS))) if recent else []
    n_new += len(await publish.store([x for x in sigs if x.day >= since]))
    return {"stats": stats, "signals": n_new}


async def _planned_officer(s, entity_id: int, p: parse.Planned, filed: date) -> int:
    """Form 144 has a coarse relationship ('Officer'): keep the title already known from Form 4."""
    known = await s.scalar(select(Officer.id).where(Officer.entity_id == entity_id, Officer.owner_cik == p.owner_cik))
    if known:
        return known
    rel = p.role.lower()
    return await upsert_officer(s, entity_id, parse.Owner(p.owner_cik, p.owner_name, p.role, "officer" in rel, "director" in rel), filed)


async def sync(days: int = 7, only: list[str] | None = None, concurrency: int = 4) -> dict:
    """Worker job: every covered company. One company failing never stops the rest."""
    if not settings().signals_enabled:
        return {"skipped": "signals_enabled is off"}
    cos = await companies(only)
    sem, total, n_new = asyncio.Semaphore(concurrency), Counter(), 0
    async with http_client() as client:
        async def one(c: Company):
            nonlocal n_new
            async with sem:
                try:
                    r = await sync_company(client, c, days)
                except (FetchError, ValueError, KeyError, httpx.HTTPError) as exc:
                    log.warning("%s: %s", c.ticker, exc)
                    total["failed_companies"] += 1
                    return
                except Exception:
                    log.exception("signals: %s crashed", c.ticker)
                    total["failed_companies"] += 1
                    return
                total.update(r["stats"])
                n_new += r["signals"]
        await asyncio.gather(*(one(c) for c in cos))
    out = {"companies": len(cos), "filings": dict(total), "signals": n_new}
    log.info("signals: %s", out)
    return out

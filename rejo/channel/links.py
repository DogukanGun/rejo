"""Model-proposed customer/supplier links for the whole universe, so channel checks reach beyond the AI stack.

One cheap call per company. Proposals are stored with origin='proposed': they never feed the living notes,
read-across or lead-lag, they are hidden in the graph unless asked for, and they become 'extracted' as soon as a
source states the link. Channel checks may use them as drivers only because every driver must also beat the naive
forecast in a walk-forward backtest, so a wrong proposal is filtered by the data."""

from __future__ import annotations

import asyncio
import logging
import re

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.db import EntityLink, session

log = logging.getLogger("rejo.channel.links")


class Partner(BaseModel):
    company: str
    ticker: str | None = Field(None, description="primary listing ticker if public")
    what: str = Field(description="what flows between them, a few words")


class LinksOut(BaseModel):
    customers: list[Partner] = Field(default_factory=list, description="largest customers, public companies only")
    suppliers: list[Partner] = Field(default_factory=list, description="most important suppliers, public companies only")


SYSTEM = """List a company's most material, well-documented business relationships with other PUBLIC companies:
up to 6 largest customers and up to 6 most important suppliers (components, materials, equipment, services, capacity).
Only relationships disclosed in filings or widely reported. If unsure, leave it out. No competitors, no investors."""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


async def _index(s) -> tuple[dict[str, int], dict[str, int]]:
    by_ticker = {t.upper(): i for i, t in (await s.execute(text("SELECT id, ticker FROM entities WHERE in_universe AND ticker IS NOT NULL"))).all()}
    by_alias = {a: i for a, i in (await s.execute(text("""
        SELECT a.alias, a.entity_id FROM entity_aliases a JOIN entities e ON e.id = a.entity_id WHERE e.in_universe"""))).all()}
    return by_ticker, by_alias


def _resolve(p: Partner, by_ticker: dict[str, int], by_alias: dict[str, int]) -> int | None:
    if p.ticker:
        t = p.ticker.upper().split(":")[-1].strip()
        if t in by_ticker:
            return by_ticker[t]
    return by_alias.get(_norm(p.company))


async def propose(only: list[int] | None = None, concurrency: int = 6) -> dict:
    async with session() as s:
        rows = (await s.execute(text("""
            SELECT id, name, ticker, sector, sub_industry, country FROM entities
            WHERE in_universe AND (CAST(:o AS int[]) IS NULL OR id = ANY(:o)) ORDER BY market_cap DESC NULLS LAST"""),
            {"o": only})).mappings().all()
        by_ticker, by_alias = await _index(s)
    stats = {"companies": len(rows), "links": 0, "unresolved": 0, "errors": 0}
    sem = asyncio.Semaphore(concurrency)

    async def one(r) -> None:
        async with sem:
            try:
                out = await llm.structured(LinksOut, system=SYSTEM, tier="bulk", effort="low", max_tokens=1200,
                                           user=f"{r['name']} ({r['ticker']}) · {r['sector']} / {r['sub_industry']} · {r['country']}")
            except Exception as exc:
                stats["errors"] += 1
                log.info("links %s: %s", r["ticker"], exc)
                return
        pairs = [(x, r["id"], p.what) for p in out.suppliers if (x := _resolve(p, by_ticker, by_alias))]
        pairs += [(r["id"], x, p.what) for p in out.customers if (x := _resolve(p, by_ticker, by_alias))]
        stats["unresolved"] += len(out.suppliers) + len(out.customers) - len(pairs)
        async with session() as s2:
            for src, dst, what in pairs:
                if src == dst:
                    continue
                q = await s2.execute(insert(EntityLink).values(src=src, dst=dst, kind="supplier_of", weight=0.4, origin="proposed",
                                                               note=what[:200], evidence_claim_ids=[]).on_conflict_do_nothing())
                stats["links"] += q.rowcount or 0
            await s2.commit()

    await asyncio.gather(*(one(r) for r in rows))
    log.info("proposed links: %s", stats)
    return stats

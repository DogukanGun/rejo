"""Deep supply web: a company's researched suppliers and customers with receipts, who depends on a supplier, the
suppliers an industry shares, research status and on-demand research."""

from __future__ import annotations

import asyncio
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.db import get_session
from rejo.supplychain import run as research

router = APIRouter(prefix="/supply")
_jobs: dict[int, asyncio.Task] = {}

REL = """SELECT r.id, r.relation, r.category, r.what, r.tier, r.importance, r.share, r.shipments, r.status, r.evidence,
            r.last_verified, r.disclosure, r.source_date, r.effective_from, r.effective_to, e.id entity_id, e.name, e.ticker, e.country, e.sector, e.industry, e.in_universe, e.domain,
            e.meta->>'listing' listing
     FROM supply_relations r JOIN entities e ON e.id = {other}
     WHERE r.{me} = :e ORDER BY CASE r.status WHEN 'verified' THEN 0 WHEN 'cited' THEN 1 ELSE 2 END,
           CASE r.importance WHEN 'sole' THEN 0 WHEN 'major' THEN 1 WHEN 'minor' THEN 2 ELSE 3 END, e.in_universe DESC, e.name"""


def _row(r) -> dict:
    d = dict(r)
    d["sources"] = sorted({x.get("source_kind") for x in d["evidence"] or [] if x.get("source_kind")})
    d["receipts"] = len(d["evidence"] or [])
    d["last_verified"] = str(d["last_verified"]) if d["last_verified"] else None
    return d


@router.get("/{eid}")
async def supply_web(eid: int, s: AsyncSession = Depends(get_session)):
    """Suppliers (who sells to it), customers (who buys from it), second-tier suppliers, and the concentration view."""
    sup = [_row(r) for r in (await s.execute(text(REL.format(other="r.supplier_id", me="buyer_id")), {"e": eid})).mappings().all()]
    cus = [_row(r) for r in (await s.execute(text(REL.format(other="r.buyer_id", me="supplier_id")), {"e": eid})).mappings().all()]
    tier2 = [dict(r) for r in (await s.execute(text("""
        SELECT r2.buyer_id via_id, v.name via_name, e.id entity_id, e.name, e.country, e.in_universe, e.ticker, r2.category, r2.what, r2.status
        FROM supply_relations r1 JOIN supply_relations r2 ON r2.buyer_id = r1.supplier_id
        JOIN entities e ON e.id = r2.supplier_id JOIN entities v ON v.id = r2.buyer_id
        WHERE r1.buyer_id = :e AND r1.status IN ('verified','cited') AND r2.status IN ('verified','cited') AND r2.supplier_id <> :e
        ORDER BY v.name, e.name LIMIT 400"""), {"e": eid})).mappings().all()]
    # Suppliers this company shares with others we track (read-across and concentration risk).
    shared = [dict(r) for r in (await s.execute(text("""
        SELECT e.id entity_id, e.name, count(DISTINCT r2.buyer_id) buyers, array_agg(DISTINCT b.ticker) FILTER (WHERE b.ticker IS NOT NULL) tickers
        FROM supply_relations r1 JOIN supply_relations r2 ON r2.supplier_id = r1.supplier_id AND r2.buyer_id <> :e
        JOIN entities e ON e.id = r1.supplier_id JOIN entities b ON b.id = r2.buyer_id
        WHERE r1.buyer_id = :e AND r1.status IN ('verified','cited') AND r2.status IN ('verified','cited')
        GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 30"""), {"e": eid})).mappings().all()]
    runs = [dict(r) for r in (await s.execute(text("""SELECT tier, status, started_at, finished_at, usd, stats, error FROM research_runs
        WHERE entity_id = :e ORDER BY started_at DESC LIMIT 5"""), {"e": eid})).mappings().all()]
    live = [x for x in sup if x["status"] in ("verified", "cited")]
    return {
        "suppliers": sup, "customers": cus, "tier2": tier2, "shared": shared,
        "summary": {"suppliers": len(live), "verified": sum(x["status"] == "verified" for x in sup), "cited": sum(x["status"] == "cited" for x in sup),
                    "unverified": sum(x["status"] == "unverified" for x in sup), "customers": len(cus),
                    "categories": Counter(x["category"] or "other" for x in live).most_common(),
                    "countries": Counter(x["country"] or "unknown" for x in live).most_common(),
                    "private": sum(not x["in_universe"] for x in live), "sole": sum(x["importance"] == "sole" for x in live),
                    "tier2": len(tier2)},
        "runs": [{**r, "started_at": str(r["started_at"]), "finished_at": str(r["finished_at"]) if r["finished_at"] else None} for r in runs],
        "running": eid in _jobs and not _jobs[eid].done(),
    }


@router.post("/{eid}/research")
async def research_now(eid: int):
    if eid in _jobs and not _jobs[eid].done():
        return {"status": "running"}
    _jobs[eid] = asyncio.create_task(research.research(eid))
    return {"status": "started"}


@router.get("/shared/top")
async def shared_suppliers(limit: int = 40, lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    """Suppliers that many companies in the lens depend on: single points of failure and read-across channels."""
    rows = (await s.execute(text("""
        SELECT e.id entity_id, e.name, e.country, e.in_universe, e.ticker, count(DISTINCT r.buyer_id) buyers,
               array_agg(DISTINCT b.ticker) FILTER (WHERE b.ticker IS NOT NULL) tickers, array_agg(DISTINCT r.category) categories
        FROM supply_relations r JOIN entities e ON e.id = r.supplier_id JOIN entities b ON b.id = r.buyer_id
        WHERE r.status IN ('verified','cited') AND b.in_universe
          AND (CAST(:lids AS int[]) IS NULL OR r.buyer_id = ANY(CAST(:lids AS int[])))
        GROUP BY 1, 2, 3, 4, 5 HAVING count(DISTINCT r.buyer_id) >= 2 ORDER BY 6 DESC, 2 LIMIT :n"""),
        {"lids": lens.ids, "n": limit})).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.get("/status/all")
async def status(s: AsyncSession = Depends(get_session)):
    done = await s.scalar(text("SELECT count(DISTINCT entity_id) FROM research_runs r JOIN entities e ON e.id = r.entity_id WHERE e.in_universe AND r.tier = 1 AND r.status = 'done'"))
    total = await s.scalar(text("SELECT count(*) FROM entities WHERE in_universe"))
    rel = dict((await s.execute(text("SELECT status, count(*) FROM supply_relations GROUP BY 1"))).all())
    spend = await s.scalar(text("SELECT coalesce(sum(usd), 0) FROM spend WHERE day = current_date AND category LIKE 'research%'"))
    failed = await s.scalar(text("SELECT count(*) FROM research_runs WHERE status = 'error' AND started_at > now() - interval '7 days'"))
    from rejo.config import settings

    return {"companies_done": done, "companies_total": total, "relations": rel, "research_usd_today": float(spend or 0),
            "research_budget": settings().research_daily_budget_usd, "failed_7d": failed,
            "suppliers_known": await s.scalar(text("SELECT count(DISTINCT supplier_id) FROM supply_relations"))}

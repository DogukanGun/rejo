"""Channel checks and earnings: chain-implied estimates vs consensus, the earnings calendar, prep sheets, post-mortems."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.channel import run as channel_run
from rejo.db import get_session
from rejo.earnings import calendar, prep

router = APIRouter()
_jobs: dict[str, asyncio.Task] = {}

LATEST = """SELECT DISTINCT ON (c.entity_id) c.*, e.name, e.sector, e.industry, e.market_cap,
       (SELECT (m.data->>'next_earnings') FROM market_snapshots m WHERE m.ticker = c.ticker ORDER BY m.day DESC LIMIT 1) next_earnings
    FROM channel_checks c JOIN entities e ON e.id = c.entity_id"""


def _row(r) -> dict:
    d = dict(r)
    for k in ("as_of", "created_at", "resolved_at"):
        if d.get(k) is not None:
            d[k] = str(d[k])
    return d


@router.get("/channel")
async def channel_list(status: str = "ok", min_z: float = 0.0, sector: str | None = None, limit: int = Query(300, le=1000),
                       lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text(f"""SELECT * FROM ({LATEST} ORDER BY c.entity_id, c.as_of DESC) x
        WHERE (:st = 'all' OR x.status = :st) AND (x.z IS NULL OR abs(x.z) >= :mz) AND (CAST(:sec AS text) IS NULL OR x.sector = :sec)
          AND (CAST(:lids AS int[]) IS NULL OR x.entity_id = ANY(CAST(:lids AS int[])))
        ORDER BY abs(coalesce(x.z, 0)) DESC, x.market_cap DESC NULLS LAST LIMIT :l"""),
        {"st": status, "mz": min_z, "sec": sector, "l": limit, "lids": lens.ids})).mappings().all()
    track = (await s.execute(text("""SELECT count(*) n, avg(abs(error)) mae,
        avg(CASE WHEN consensus IS NOT NULL AND actual IS NOT NULL THEN (abs(implied - actual) < abs(consensus - actual))::int END) closer_than_consensus
        FROM channel_checks WHERE actual IS NOT NULL"""))).mappings().first()
    counts = dict((await s.execute(text(f"""SELECT status, count(*) FROM ({LATEST} ORDER BY c.entity_id, c.as_of DESC) x
        WHERE CAST(:lids AS int[]) IS NULL OR x.entity_id = ANY(CAST(:lids AS int[])) GROUP BY 1"""), {"lids": lens.ids})).all())
    return {"items": [_row(r) for r in rows], "track_record": dict(track), "counts": counts}


@router.get("/channel/{eid}")
async def channel_one(eid: int, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("SELECT * FROM channel_checks WHERE entity_id = :e ORDER BY as_of DESC LIMIT 20"), {"e": eid})).mappings().all()
    if not rows:
        raise HTTPException(404, "no channel check for this company yet")
    return {"latest": _row(rows[0]), "history": [_row(r) for r in rows[1:]]}


@router.post("/channel/{eid}/run")
async def channel_run_one(eid: int):
    return await channel_run.check(eid)


@router.get("/earnings")
async def earnings(days: int = Query(35, le=120), covered: bool = False, lens: Lens = Depends(lens_dep)):
    return {"items": [{**r, "report_date": str(r["report_date"])} for r in await calendar.upcoming(days=days, only_covered=covered)
                      if lens.has(r["entity_id"])]}


@router.get("/earnings/{eid}")
async def earnings_one(eid: int, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""SELECT id, stage, report_date, data, memo, updated_at FROM earnings_preps WHERE entity_id = :e
        ORDER BY report_date DESC, CASE stage WHEN 'post' THEN 0 WHEN 'day' THEN 1 ELSE 2 END LIMIT 12"""), {"e": eid})).mappings().all()
    return {"items": [{**dict(r), "report_date": str(r["report_date"]), "updated_at": str(r["updated_at"])} for r in rows]}


@router.post("/earnings/{eid}/prep")
async def earnings_prep(eid: int):
    """Build (or rebuild) the prep sheet for the company's next print. Runs in the background; poll GET /earnings/{eid}."""
    key = f"prep:{eid}"
    if key in _jobs and not _jobs[key].done():
        return {"status": "running"}
    _jobs[key] = asyncio.create_task(prep.build(eid, "pre", enforce_budget=False))
    return {"status": "started"}


@router.get("/theses/{tid}/prints")
async def thesis_prints(tid: int, s: AsyncSession = Depends(get_session)):
    """The next prints of the companies a thesis depends on, with consensus and the chain-implied gap."""
    rows = (await s.execute(text("""
        WITH ids AS (SELECT DISTINCT unnest(entity_ids) eid FROM pillars WHERE thesis_id = :t
                     UNION SELECT DISTINCT unnest(entity_ids) FROM falsifiers WHERE thesis_id = :t AND status = 'open')
        SELECT e.id entity_id, e.name, e.ticker, (m.data->>'next_earnings') report_date, m.data->'consensus'->'0q'->>'revenue_avg' consensus,
               cc.implied, cc.gap, cc.z, cc.status
        FROM ids JOIN entities e ON e.id = ids.eid
        LEFT JOIN LATERAL (SELECT data FROM market_snapshots WHERE ticker = e.ticker ORDER BY day DESC LIMIT 1) m ON true
        LEFT JOIN LATERAL (SELECT implied, gap, z, status FROM channel_checks WHERE entity_id = e.id ORDER BY as_of DESC LIMIT 1) cc ON true
        WHERE e.ticker IS NOT NULL AND (m.data->>'next_earnings')::date >= current_date - 3
        ORDER BY (m.data->>'next_earnings')::date LIMIT 8"""), {"t": tid})).mappings().all()
    return {"items": [dict(r) for r in rows]}

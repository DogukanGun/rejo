"""Seed every note, then keep them fresh: rebuild dirty notes at most hourly, inside the notes budget.

Order: notes never written first (companies before edges, since edge notes quote both companies' headlines), then
stale notes by priority. A note is rebuilt only when it is dirty and its last build is over an hour old."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import text

from rejo import events, llm
from rejo.config import settings
from rejo.db import session
from rejo.notes import store, write

log = logging.getLogger("rejo.notes")
EST_USD = 0.006          # headroom per note (company ~$0.005, edge ~$0.003 at bulk prices)
MIN_INTERVAL_MIN = 60    # debounce: at most one rewrite per note per hour


async def spent_today() -> float:
    async with session() as s:
        v = await s.scalar(text("""SELECT coalesce(sum(usd), 0) FROM llm_calls WHERE purpose IN ('CompanyNoteOut','EdgeNoteOut')
            AND created_at >= date_trunc('day', now())"""))
    return float(v or 0)


async def due(limit: int) -> list[int]:
    async with session() as s:
        return list((await s.execute(text("""
            SELECT id FROM notes
            WHERE dirty AND (last_built_at IS NULL OR last_built_at < now() - make_interval(mins => :m))
            ORDER BY (last_built_at IS NULL) DESC, (kind = 'entity') DESC, priority DESC, dirty_since
            LIMIT :n"""), {"m": MIN_INTERVAL_MIN, "n": limit})).scalars().all())


async def rebuild(max_notes: int = 60, concurrency: int = 6) -> dict:
    st = settings()
    res = {"built": 0, "versions": 0, "unchanged": 0, "errors": 0, "stopped": None}
    if not st.notes_enabled or not llm.available():
        res["stopped"] = "disabled"
        return res
    left = st.notes_daily_budget_usd - await spent_today()
    n = min(max_notes, int(max(0, left) / EST_USD))
    if n <= 0:
        res["stopped"] = "notes budget"
        return res
    ids = await due(n)
    sem = asyncio.Semaphore(concurrency)

    async def one(nid: int) -> None:
        async with sem:
            try:
                r = await write.write(nid)
            except llm.BudgetExceeded:
                res["stopped"] = "LLM budget"
                return
            except Exception as exc:
                log.warning("note %s failed: %s", nid, exc)
                res["errors"] += 1
                return
        res["built"] += 1
        if r["created"]:
            res["versions"] += 1
            await events.publish("note.updated", note=r["note"], evidence=r["evidence"])
        else:
            res["unchanged"] += 1

    # Companies before edges within a batch, so edge notes can quote fresh company headlines.
    async with session() as s:
        kinds = dict((await s.execute(text("SELECT id, kind FROM notes WHERE id = ANY(:i)"), {"i": ids})).all())
    await asyncio.gather(*(one(i) for i in ids if kinds.get(i) == "entity"))
    await asyncio.gather(*(one(i) for i in ids if kinds.get(i) == "edge"))
    log.info("notes: %s", res)
    return res


async def seed(batch: int = 60) -> dict:
    """Create every note row, then write until done or the notes budget for today is spent."""
    out = {"rows": await store.ensure_all(), "built": 0}
    while True:
        r = await rebuild(max_notes=batch)
        out["built"] += r["built"]
        if r["built"] == 0 or r["stopped"]:
            out["stopped"] = r["stopped"] or "nothing due"
            break
    out["usd_today"] = round(await spent_today(), 3)
    return out


async def status() -> dict:
    async with session() as s:
        rows = (await s.execute(text("""SELECT kind, count(*) total, count(*) FILTER (WHERE version > 0) written,
            count(*) FILTER (WHERE dirty) dirty, count(*) FILTER (WHERE basis = 'evidence') evidence
            FROM notes GROUP BY kind"""))).mappings().all()
    return {"kinds": [dict(r) for r in rows], "usd_today": round(await spent_today(), 3),
            "budget": settings().notes_daily_budget_usd, "at": datetime.now(timezone.utc).isoformat()}

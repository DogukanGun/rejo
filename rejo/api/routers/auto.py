"""Autonomous thesis engine: readiness leaderboard, manual tick, keep/dismiss from the inbox, track record."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from rejo.auth.routes import admin_only
from rejo.db import User
from rejo.api.lens import Lens, lens_dep
from rejo.autothesis import backfill, run
from rejo.config import settings
from rejo.db import AutoCandidate, Thesis, session

router = APIRouter()
_running: dict = {"task": None, "last": None}


@router.get("/auto/candidates")
async def candidates(limit: int = 80, lens: Lens = Depends(lens_dep)):
    async with session() as s:
        stmt = select(AutoCandidate).order_by(AutoCandidate.score.desc())
        if not lens.all:
            stmt = stmt.where(AutoCandidate.entity_ids.overlap(lens.ids or [-1]))
        rows = (await s.scalars(stmt.limit(limit))).all()
        titles = dict((await s.execute(select(Thesis.id, Thesis.title).where(
            Thesis.id.in_([c.thesis_id for c in rows if c.thesis_id])))).all())
    st = settings()
    return {"enabled": st.auto_thesis_enabled, "per_day": st.auto_thesis_per_day, "used": await run.used_today(),
            "running": bool(_running["task"] and not _running["task"].done()), "last": _running["last"],
            "items": [{"id": c.id, "topic_key": c.topic_key, "kind": c.kind, "label": c.label, "score": c.score,
                       "state": c.state, "reason": c.reason, "stats": c.stats, "thesis_id": c.thesis_id,
                       "thesis_title": titles.get(c.thesis_id), "built_at": c.built_at, "updated_at": c.updated_at,
                       "entity_ids": c.entity_ids} for c in rows]}


@router.post("/auto/run")
async def run_now():
    """Start a tick in the background (it can take a few minutes); poll /auto/candidates for `running`."""
    if _running["task"] and not _running["task"].done():
        return {"started": False, "running": True}

    async def go():
        try:
            _running["last"] = await run.tick()
        except Exception as exc:
            _running["last"] = {"error": f"{type(exc).__name__}: {exc}"}

    _running["task"] = asyncio.create_task(go())
    return {"started": True}


@router.post("/theses/{tid}/keep")
async def keep(tid: int, _: User = Depends(admin_only)):
    """House theses are shared: keeping or dismissing one is an admin decision. Users fork one to make it theirs."""
    async with session() as s:
        if not await s.get(Thesis, tid):
            raise HTTPException(404)
    await run.keep(tid)
    return {"ok": True}


@router.post("/theses/{tid}/dismiss")
async def dismiss(tid: int, _: User = Depends(admin_only)):
    async with session() as s:
        if not await s.get(Thesis, tid):
            raise HTTPException(404)
    await run.dismiss(tid)
    return {"ok": True}


@router.get("/track-record/provisional")
async def provisional():
    return await backfill.provisional()

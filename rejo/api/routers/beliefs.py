"""Belief ledger API: probability timeline (time machine), drift flags, decisions, resolution, memo, calibration."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from rejo.beliefs import ledger
from rejo.db import session
from rejo.thesis.access import get_editable, get_visible


async def _see(tid: int) -> None:
    async with session() as s:
        await get_visible(s, tid)


async def _edit(tid: int) -> None:
    async with session() as s:
        await get_editable(s, tid)

router = APIRouter()


@router.get("/theses/{tid}/beliefs")
async def beliefs(tid: int):
    await _see(tid)
    tl = await ledger.timeline(tid)
    return {**tl, "drift": await ledger.drift(tid), "decisions": await ledger.decisions_report(tid)}


@router.post("/theses/{tid}/pillars/ensure")
async def ensure(tid: int):
    await _edit(tid)
    return {"created": await ledger.ensure_pillars(tid)}


class DecisionIn(BaseModel):
    action: str
    ticker: str | None = None
    side: str = "long"
    size_pct: float | None = None
    price: float | None = None
    author: str = "me"
    note: str = ""


@router.post("/theses/{tid}/decisions")
async def decide(tid: int, body: DecisionIn):
    if body.action not in ("open", "add", "trim", "close", "pass"):
        raise HTTPException(400, "action must be open|add|trim|close|pass")
    await _see(tid)  # a decision on a house thesis is the user's own record
    d = await ledger.record_decision(tid, body.action, body.ticker, body.side, body.size_pct, body.price, body.author, body.note)
    return {"id": d.id, "price": d.price, "p_at": d.p_at}


class ResolveIn(BaseModel):
    outcome: str
    note: str = ""


@router.post("/theses/{tid}/resolve")
async def resolve(tid: int, body: ResolveIn):
    if body.outcome not in ("right", "wrong", "partial"):
        raise HTTPException(400, "outcome must be right|wrong|partial")
    await _edit(tid)
    return await ledger.resolve(tid, body.outcome, body.note)


@router.get("/theses/{tid}/memo", response_class=PlainTextResponse)
async def memo(tid: int):
    await _see(tid)
    return await ledger.memo(tid)


@router.get("/theses/{tid}/report")
async def report(tid: int):
    """The IC memo as structured content plus its audit appendix (rendered as the printable PDF). Logged as an export."""
    from rejo.thesis.report import report as build

    await _see(tid)
    return await build(tid)


@router.get("/calibration")
async def calibration():
    return await ledger.calibration()

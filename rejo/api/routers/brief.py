"""Mind-change brief API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from rejo.api.lens import Lens, lens_dep
from rejo.brief import rank

router = APIRouter()


@router.post("/brief")
async def make_brief(budget: int = Query(10, ge=2, le=120), hours: int | None = Query(None, le=24 * 30), lens: Lens = Depends(lens_dep)):
    since = datetime.now(timezone.utc) - timedelta(hours=hours) if hours else None
    b = await rank.build(budget, since, lens)
    from rejo import events

    await events.publish("brief.ready", brief_id=b["id"], n=len(b["items"]))
    return b


@router.get("/brief/latest")
async def latest(lens: Lens = Depends(lens_dep)):
    return await rank.get(lens=lens) or {"id": None, "items": [], "summary": "No brief yet."}


@router.post("/brief/items/{iid}/feedback")
async def fb(iid: int, body: dict):
    if body.get("kind") not in ("useful", "noise", "read"):
        raise HTTPException(400)
    await rank.feedback(iid, body["kind"])
    return {"ok": True}

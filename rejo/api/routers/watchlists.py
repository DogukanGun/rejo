"""Watchlists, saved searches (optionally alerts), and the alerts inbox."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.routers.common import claim_row
from rejo.auth import uid
from rejo.db import AlertHit, Claim, Entity, Item, SavedSearch, Source, Watchlist, WatchlistEntity, get_session

router = APIRouter()


async def _own(s: AsyncSession, wid: int) -> Watchlist:
    w = await s.get(Watchlist, wid)
    if not w or w.user_id != uid():
        raise HTTPException(404)
    return w


async def _own_search(s: AsyncSession, sid: int) -> SavedSearch:
    x = await s.get(SavedSearch, sid)
    if not x or x.user_id != uid():
        raise HTTPException(404)
    return x


class WatchlistIn(BaseModel):
    name: str
    entity_ids: list[int] = []


@router.get("/watchlists")
async def watchlists(s: AsyncSession = Depends(get_session)):
    lists = (await s.scalars(select(Watchlist).where(Watchlist.user_id == uid()).order_by(Watchlist.name))).all()
    members = (await s.execute(select(WatchlistEntity.watchlist_id, Entity.id, Entity.name, Entity.ticker, Entity.kind)
                               .join(Entity, Entity.id == WatchlistEntity.entity_id)
                               .where(WatchlistEntity.watchlist_id.in_([w.id for w in lists] or [-1])))).all()
    by: dict[int, list] = {}
    for wid, eid, name, tk, kind in members:
        by.setdefault(wid, []).append({"id": eid, "name": name, "ticker": tk, "kind": kind})
    return [{"id": w.id, "name": w.name, "created_at": w.created_at, "entities": sorted(by.get(w.id, []), key=lambda e: e["name"])}
            for w in lists]


@router.post("/watchlists")
async def create_watchlist(body: WatchlistIn, s: AsyncSession = Depends(get_session)):
    w = Watchlist(name=body.name.strip()[:80], user_id=uid())
    s.add(w)
    await s.flush()
    for eid in set(body.entity_ids):
        s.add(WatchlistEntity(watchlist_id=w.id, entity_id=eid))
    await s.commit()
    return {"id": w.id}


@router.post("/watchlists/{wid}/entities/{eid}")
async def add_entity(wid: int, eid: int, s: AsyncSession = Depends(get_session)):
    await _own(s, wid)
    await s.execute(insert(WatchlistEntity).values(watchlist_id=wid, entity_id=eid).on_conflict_do_nothing())
    await s.commit()
    return {"ok": True}


@router.delete("/watchlists/{wid}/entities/{eid}")
async def remove_entity(wid: int, eid: int, s: AsyncSession = Depends(get_session)):
    await _own(s, wid)
    await s.execute(delete(WatchlistEntity).where(WatchlistEntity.watchlist_id == wid, WatchlistEntity.entity_id == eid))
    await s.commit()
    return {"ok": True}


@router.delete("/watchlists/{wid}")
async def delete_watchlist(wid: int, s: AsyncSession = Depends(get_session)):
    await _own(s, wid)
    await s.execute(delete(Watchlist).where(Watchlist.id == wid))
    await s.commit()
    return {"ok": True}


class SearchIn(BaseModel):
    name: str
    params: dict = {}
    alert: bool = False


@router.get("/searches")
async def searches(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(SavedSearch, func.count(AlertHit.id).filter(AlertHit.read.is_(False)))
                            .outerjoin(AlertHit, AlertHit.search_id == SavedSearch.id).where(SavedSearch.user_id == uid())
                            .group_by(SavedSearch.id)
                            .order_by(SavedSearch.created_at.desc()))).all()
    return [{"id": x.id, "name": x.name, "params": x.params, "alert": x.alert, "unread": n, "created_at": x.created_at}
            for x, n in rows]


@router.post("/searches")
async def create_search(body: SearchIn, s: AsyncSession = Depends(get_session)):
    top = await s.scalar(select(func.coalesce(func.max(Claim.id), 0)))  # alerts start from now, not from history
    x = SavedSearch(user_id=uid(), name=body.name.strip()[:120], params={k: v for k, v in body.params.items() if v}, alert=body.alert,
                    last_seen_claim_id=top)
    s.add(x)
    await s.commit()
    return {"id": x.id}


@router.patch("/searches/{sid}")
async def update_search(sid: int, body: SearchIn, s: AsyncSession = Depends(get_session)):
    x = await _own_search(s, sid)
    x.name, x.alert = body.name.strip()[:120], body.alert
    if body.params:
        x.params = {k: v for k, v in body.params.items() if v}
    await s.commit()
    return {"ok": True}


@router.delete("/searches/{sid}")
async def delete_search(sid: int, s: AsyncSession = Depends(get_session)):
    await _own_search(s, sid)
    await s.execute(delete(SavedSearch).where(SavedSearch.id == sid))
    await s.commit()
    return {"ok": True}


@router.get("/alerts")
async def alerts(unread_only: bool = False, s: AsyncSession = Depends(get_session)):
    q = (select(AlertHit, SavedSearch.name, Claim, Source, Item).join(SavedSearch, SavedSearch.id == AlertHit.search_id)
         .join(Claim, Claim.id == AlertHit.claim_id).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id))
    q = q.where(SavedSearch.user_id == uid())
    if unread_only:
        q = q.where(AlertHit.read.is_(False))
    rows = (await s.execute(q.order_by(AlertHit.created_at.desc()).limit(300))).all()
    return [{"id": h.id, "search_id": h.search_id, "search": name, "read": h.read, "created_at": h.created_at,
             "claim": claim_row(c, src, it)} for h, name, c, src, it in rows]


@router.post("/alerts/read")
async def mark_read(body: dict, s: AsyncSession = Depends(get_session)):
    mine = select(SavedSearch.id).where(SavedSearch.user_id == uid())
    q = AlertHit.__table__.update().values(read=True).where(AlertHit.search_id.in_(mine))
    if body.get("ids"):
        q = q.where(AlertHit.id.in_(body["ids"]))
    elif body.get("search_id"):
        q = q.where(AlertHit.search_id == body["search_id"])
    await s.execute(q)
    await s.commit()
    return {"ok": True}

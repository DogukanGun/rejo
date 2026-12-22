"""Company signals API. The signals are shared research (no tenant data); a watchlist filter is checked for ownership."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.auth import uid
from rejo.db import CompanySignal, Entity, InsiderTrade, Officer, Watchlist, WatchlistEntity, get_session
from rejo.signals import KINDS

router = APIRouter(tags=["signals"])


def _row(g: CompanySignal, e: Entity) -> dict:
    return {"id": g.id, "kind": g.kind, "label": KINDS.get(g.kind, g.kind), "day": g.day, "title": g.title, "detail": g.detail,
            "value": g.value, "severity": g.severity, "url": g.url, "claim_id": g.claim_id, "item_id": g.item_id,
            "entity": {"id": e.id, "name": e.name, "ticker": e.ticker}}


@router.get("/signals")
async def signals(kind: str | None = None, days: int = Query(30, ge=1, le=800), watchlist: int | None = None,
                  min_severity: int = Query(1, ge=1, le=3), limit: int = Query(200, ge=1, le=500),
                  lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    where = [CompanySignal.day >= datetime.now(UTC).date() - timedelta(days=days), CompanySignal.severity >= min_severity]
    if not lens.all:
        where.append(CompanySignal.entity_id.in_(lens.ids or [-1]))
    if watchlist is not None:
        w = await s.get(Watchlist, watchlist)
        if not w or w.user_id != uid():
            raise HTTPException(404)
        mine = select(WatchlistEntity.entity_id).where(WatchlistEntity.watchlist_id == watchlist)
        ciks = select(Entity.cik).where(Entity.id.in_(mine), Entity.cik.is_not(None))
        where.append(CompanySignal.entity_id.in_(select(Entity.id).where(Entity.id.in_(mine) | Entity.cik.in_(ciks))))
    counts = dict((await s.execute(select(CompanySignal.kind, func.count()).where(*where).group_by(CompanySignal.kind))).all())
    if kind:
        where.append(CompanySignal.kind == kind)
    rows = (await s.execute(select(CompanySignal, Entity).join(Entity, Entity.id == CompanySignal.entity_id).where(*where)
                            .order_by(CompanySignal.day.desc(), CompanySignal.severity.desc(), CompanySignal.id.desc()).limit(limit))).all()
    return {"items": [_row(g, e) for g, e in rows], "total": sum(counts.values()),
            "kinds": [{"kind": k, "label": v, "n": counts.get(k, 0)} for k, v in KINDS.items()]}


@router.get("/entities/{eid}/signals")
async def entity_signals(eid: int, days: int = Query(365, ge=1, le=800), s: AsyncSession = Depends(get_session)):
    e = await s.get(Entity, eid)
    if not e:
        raise HTTPException(404)
    # Share classes (GOOG/GOOGL) file once: the other class shows the same signals.
    ids = [eid] if not e.cik else (await s.scalars(select(Entity.id).where(Entity.cik == e.cik))).all()
    since = datetime.now(UTC).date() - timedelta(days=days)
    rows = (await s.execute(select(CompanySignal, Entity).join(Entity, Entity.id == CompanySignal.entity_id)
                            .where(CompanySignal.entity_id.in_(ids), CompanySignal.day >= since)
                            .order_by(CompanySignal.day.desc(), CompanySignal.id.desc()).limit(200))).all()
    trades = (await s.execute(
        select(InsiderTrade.accession, InsiderTrade.filed, InsiderTrade.code, InsiderTrade.plan_10b5_1, InsiderTrade.url, Officer.name, Officer.role,
               func.sum(InsiderTrade.shares), func.sum(InsiderTrade.value), func.min(InsiderTrade.day))
        .outerjoin(Officer, Officer.id == InsiderTrade.officer_id)
        .where(InsiderTrade.entity_id.in_(ids), InsiderTrade.filed >= since, InsiderTrade.superseded.is_(False),
               InsiderTrade.code.in_(["P", "S", "144"]))
        .group_by(InsiderTrade.accession, InsiderTrade.filed, InsiderTrade.code, InsiderTrade.plan_10b5_1, InsiderTrade.url, Officer.name, Officer.role)
        .order_by(InsiderTrade.filed.desc()).limit(80))).all()
    officers = (await s.scalars(select(Officer).where(Officer.entity_id.in_(ids), Officer.is_officer | Officer.is_director,
                                                      Officer.last_seen >= datetime.now(UTC).date() - timedelta(days=550))
                                .order_by(Officer.is_officer.desc(), Officer.name))).all()
    return {"signals": [_row(g, x) for g, x in rows],
            "trades": [{"accession": a, "filed": f, "code": c, "plan": p, "url": u, "name": n, "role": r, "shares": sh, "value": v, "day": d}
                       for a, f, c, p, u, n, r, sh, v, d in trades],
            "officers": [{"name": o.name, "role": o.role, "last_seen": o.last_seen} for o in officers]}

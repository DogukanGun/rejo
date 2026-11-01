"""One entity: what the evidence says about it, over time."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.routers.common import series, today
from rejo.api.routers.radar import _price_moves, _thesis_links
from rejo.db import Entity, EntityAlias, get_session

router = APIRouter()


@router.get("/entities")
async def entities(q: str = "", kind: str = "", limit: int = Query(50, le=500), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""
        SELECT en.id, en.name, en.kind, en.ticker, count(c.id) n
        FROM entities en LEFT JOIN claims c ON en.id = ANY(c.entity_ids)
        WHERE (:q = '' OR en.name ILIKE :ql OR en.id IN (SELECT entity_id FROM entity_aliases WHERE alias LIKE :qa))
          AND (:kind = '' OR en.kind = :kind)
        GROUP BY en.id ORDER BY n DESC LIMIT :limit"""),
        {"q": q, "ql": f"%{q}%", "qa": f"{q.lower()}%", "kind": kind, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/entities/{eid}")
async def entity(eid: int, days: int = Query(90, le=365), s: AsyncSession = Depends(get_session)):
    e = await s.get(Entity, eid)
    if not e:
        raise HTTPException(404)
    aliases = (await s.scalars(select(EntityAlias.alias).where(EntityAlias.entity_id == eid))).all()
    start = today() - timedelta(days=days)
    daily = (await s.execute(text(
        "SELECT day, n, n_act, n_inv, n_up, n_down FROM entity_daily WHERE entity_id = :e AND day > :s ORDER BY day"),
        {"e": eid, "s": start})).mappings().all()
    by = {k: {r["day"]: r[k] for r in daily} for k in ("n", "n_act", "n_inv", "n_up", "n_down")}
    activity = {k: series(v, days) for k, v in by.items()}
    totals = (await s.execute(text("""
        SELECT count(*) n, count(*) FILTER (WHERE decision='act') act, count(*) FILTER (WHERE decision='investigate') inv,
               count(DISTINCT source_id) sources, min(as_of) first_seen, max(as_of) last_seen
        FROM claims WHERE :e = ANY(entity_ids)"""), {"e": eid})).mappings().one()
    metrics_rows = (await s.execute(text("""
        SELECT metric_key, metric_period, unit, as_of, value, id, text
        FROM claims WHERE :e = ANY(entity_ids) AND metric_key IS NOT NULL AND metric_key <> 'market_prob'
          AND value IS NOT NULL ORDER BY as_of"""), {"e": eid})).mappings().all()
    metrics: dict[str, dict] = {}
    for r in metrics_rows:
        key = r["metric_key"] + (f" ({r['metric_period']})" if r["metric_period"] else "")
        m = metrics.setdefault(key, {"key": key, "unit": r["unit"], "points": []})
        m["points"].append({"as_of": r["as_of"], "value": r["value"], "claim_id": r["id"], "text": r["text"]})
    metric_list = sorted((m for m in metrics.values() if len(m["points"]) >= 2), key=lambda m: -len(m["points"]))[:12]
    markets = (await s.execute(text("""
        SELECT c.id, c.as_of, c.value, i.title, i.url, i.meta->>'market_id' market_id
        FROM claims c JOIN items i ON i.id = c.item_id
        WHERE :e = ANY(c.entity_ids) AND c.metric_key = 'market_prob' ORDER BY c.as_of"""), {"e": eid})).mappings().all()
    mk: dict[str, dict] = {}
    for r in markets:
        m = mk.setdefault(r["market_id"] or r["title"], {"title": r["title"].split(" — ")[0], "url": r["url"], "points": []})
        m["points"].append({"as_of": r["as_of"], "value": r["value"]})
    source_mix = (await s.execute(text("""
        SELECT src.channel, coalesce(src.tier,'U') tier, count(*) n FROM claims c JOIN sources src ON src.id = c.source_id
        WHERE :e = ANY(c.entity_ids) GROUP BY 1,2 ORDER BY 3 DESC"""), {"e": eid})).mappings().all()
    co = (await s.execute(text("""
        SELECT en.id, en.name, en.kind, count(*) shared
        FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) o(eid) JOIN entities en ON en.id = o.eid
        WHERE :e = ANY(c.entity_ids) AND o.eid <> :e GROUP BY en.id ORDER BY shared DESC LIMIT 15"""),
        {"e": eid})).mappings().all()
    theses = (await _thesis_links(s, [eid])).get(eid, [])
    price = (await _price_moves([e.ticker])).get(e.ticker) if e.ticker else None
    return {"id": e.id, "name": e.name, "kind": e.kind, "ticker": e.ticker, "aliases": sorted(aliases),
            "sector": e.sector, "sub_industry": e.sub_industry, "country": e.country, "domain": e.domain,
            "market_cap": e.market_cap, "in_universe": e.in_universe, "summary": (e.meta or {}).get("summary"),
            "employees": (e.meta or {}).get("employees"), "local_name": (e.meta or {}).get("local_name"),
            "totals": dict(totals), "activity": activity, "days": days, "metrics": metric_list,
            "markets": list(mk.values())[:8], "source_mix": [dict(r) for r in source_mix],
            "co_mentions": [dict(r) for r in co], "theses": theses, "price_30d": price}

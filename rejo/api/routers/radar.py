"""Entity radar: which companies / technologies the evidence is moving on, ranked by momentum.

velocity = claims in the window / (claims per same-length window over the 28 days before it).
Breadth = distinct sources in the window. One-source chatter is hidden by min_sources.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import oid, uid
from rejo.thesis.access import VISIBLE_SQL
from rejo.api.routers.common import TTLCache, series, today
from rejo.api.lens import Lens, lens_dep
from rejo.db import get_session

router = APIRouter()
_prices = TTLCache(3600)

RADAR_SQL = text("""
WITH win AS (
  SELECT entity_id, sum(n)::int n, sum(n_act)::int n_act, sum(n_inv)::int n_inv, sum(n_up)::int n_up, sum(n_down)::int n_down
  FROM entity_daily WHERE day > :start GROUP BY entity_id),
base AS (
  SELECT entity_id, sum(n)::int n FROM entity_daily WHERE day > :base_start AND day <= :start GROUP BY entity_id),
breadth AS (
  SELECT e.entity_id, count(DISTINCT c.source_id) n_sources
  FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(entity_id)
  WHERE c.as_of > :start AND coalesce(c.decision,'') <> 'discard' GROUP BY e.entity_id)
SELECT en.id, en.name, en.kind, en.ticker, w.n, w.n_act, w.n_inv, w.n_up, w.n_down,
       coalesce(b.n, 0) base_n, br.n_sources
FROM win w JOIN entities en ON en.id = w.entity_id
LEFT JOIN base b ON b.entity_id = w.entity_id
JOIN breadth br ON br.entity_id = w.entity_id
WHERE br.n_sources >= :min_sources AND (:kind = '' OR en.kind = :kind)
""")


@router.get("/radar")
async def radar(window: int = Query(7, ge=1, le=30), kind: str = "", layer: str = "", min_sources: int = 2,
                with_theses: bool = False, limit: int = Query(150, le=500), stage: str = "", lens: Lens = Depends(lens_dep),
                s: AsyncSession = Depends(get_session)):
    end = today()
    start = end - timedelta(days=window)
    base_start = start - timedelta(days=28)
    rows = (await s.execute(RADAR_SQL, {"start": start, "base_start": base_start, "min_sources": min_sources,
                                        "kind": kind})).mappings().all()
    if not lens.all:
        rows = [r for r in rows if lens.has(r["id"])]
    ids = [r["id"] for r in rows]
    if not ids:
        return {"window": window, "items": [], "alerts": await _alerts(s), "lens": lens.as_dict()}
    # Layer filter + layers per entity (from their claims in the window).
    # Dominant layers only: a layer counts when >=25% of the entity's window claims carry it
    # (claims inherit their source's broad tags, so "all five" is noise).
    layer_counts: dict[int, dict[str, int]] = {}
    for eid, l, n in (await s.execute(text("""
        SELECT e.entity_id, l, count(*) FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(entity_id)
        CROSS JOIN LATERAL unnest(c.layers) l WHERE c.as_of > :start AND e.entity_id = ANY(:ids) GROUP BY 1, 2"""),
            {"start": start, "ids": ids})).all():
        layer_counts.setdefault(eid, {})[l] = n
    nclaims = {r["id"]: r["n"] for r in rows}
    layers = {eid: [l for l, n in lc.items() if n >= 0.25 * nclaims.get(eid, 1)] for eid, lc in layer_counts.items()}
    daily: dict[int, dict] = {}
    for eid, day, n, n_act in (await s.execute(text(
            "SELECT entity_id, day, n, n_act FROM entity_daily WHERE entity_id = ANY(:ids) AND day > :d"),
            {"ids": ids, "d": end - timedelta(days=30)})).all():
        daily.setdefault(eid, {"n": {}, "act": {}})
        daily[eid]["n"][day], daily[eid]["act"][day] = n, n_act
    latest = {r[0]: {"id": r[1], "text": r[2], "as_of": r[3]} for r in (await s.execute(text("""
        SELECT DISTINCT ON (e.entity_id) e.entity_id, c.id, c.text, c.as_of
        FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(entity_id)
        WHERE e.entity_id = ANY(:ids) AND c.decision IN ('act','investigate') AND coalesce(c.metric_key,'') <> 'market_prob'
        ORDER BY e.entity_id, (c.decision='act') DESC, c.as_of DESC, c.score DESC"""), {"ids": ids})).all()}
    theses = await _thesis_links(s, ids)
    meta = {r[0]: r for r in (await s.execute(text("SELECT id, industry, stage, sector FROM entities WHERE id = ANY(:i)"), {"i": ids})).all()}
    out = []
    for r in rows:
        eid = r["id"]
        if layer and layer not in (layers.get(eid) or []):
            continue
        if stage and (meta.get(eid) or (None,) * 4)[2] != stage:
            continue
        if with_theses and eid not in theses:
            continue
        per_window_base = r["base_n"] / (28 / window)
        # Under 5 baseline claims the ratio is noise (young corpus / new entity): report it as new (None).
        velocity = round(r["n"] / per_window_base, 2) if r["base_n"] >= 5 else None
        momentum = r["n"] * (1 + 2 * r["n_act"] / max(1, r["n"])) * (min(velocity, 5) if velocity else 2) * min(r["n_sources"], 10) ** 0.5
        d = daily.get(eid, {"n": {}, "act": {}})
        m = meta.get(eid) or (None, None, None, None)
        out.append({**dict(r), "layers": sorted(layers.get(eid) or []), "industry": m[1], "stage": m[2], "sector": m[3], "velocity": velocity,
                    "momentum": round(momentum, 1), "spark": series(d["n"], 30), "spark_act": series(d["act"], 30),
                    "latest": latest.get(eid), "theses": theses.get(eid, [])})
    out.sort(key=lambda x: -x["momentum"])
    out = out[:limit]
    moves = await _price_moves([x["ticker"] for x in out if x["ticker"]])
    for x in out:
        x["price_30d"] = moves.get(x["ticker"]) if x["ticker"] else None
    return {"window": window, "items": out, "alerts": await _alerts(s), "lens": lens.as_dict()}


async def _thesis_links(s: AsyncSession, ids: list[int]) -> dict[int, list[dict]]:
    rows = (await s.execute(text("""
        SELECT DISTINCT e.entity_id, t.id, t.title, t.status,
          (SELECT count(*) FROM thesis_events ev WHERE ev.thesis_id = t.id AND NOT ev.reviewed
             AND ev.kind IN ('kill_risk','revise','strengthen')) open_events
        FROM theses t JOIN thesis_claims tc ON tc.thesis_id = t.id JOIN claims c ON c.id = tc.claim_id
        CROSS JOIN LATERAL unnest(c.entity_ids) e(entity_id)
        WHERE t.superseded_by IS NULL AND e.entity_id = ANY(:ids) AND """ + VISIBLE_SQL + """
        UNION
        SELECT DISTINCT e.entity_id, t.id, t.title, t.status,
          (SELECT count(*) FROM thesis_events ev WHERE ev.thesis_id = t.id AND NOT ev.reviewed
             AND ev.kind IN ('kill_risk','revise','strengthen'))
        FROM theses t JOIN falsifiers f ON f.thesis_id = t.id CROSS JOIN LATERAL unnest(f.entity_ids) e(entity_id)
        WHERE t.superseded_by IS NULL AND e.entity_id = ANY(:ids) AND """ + VISIBLE_SQL), {"ids": ids, "uid": uid(), "oid": oid()})).all()
    out: dict[int, list[dict]] = {}
    for eid, tid, title, status, open_ev in rows:
        if not any(x["id"] == tid for x in out.get(eid, [])):
            out.setdefault(eid, []).append({"id": tid, "title": title, "status": status, "open_events": open_ev})
    return out


async def _alerts(s: AsyncSession) -> dict:
    events = (await s.execute(text("""
        SELECT ev.id, ev.thesis_id, t.title, ev.kind, ev.match, ev.detail, ev.created_at, c.text
        FROM thesis_events ev JOIN theses t ON t.id = ev.thesis_id LEFT JOIN claims c ON c.id = ev.claim_id
        WHERE NOT ev.reviewed AND ev.kind IN ('kill_risk','revise','strengthen') AND """ + VISIBLE_SQL + """
        ORDER BY ev.created_at DESC LIMIT 20"""), {"uid": uid(), "oid": oid()})).mappings().all()
    spend = (await s.execute(text("SELECT category, usd FROM spend WHERE day = :d"), {"d": today()})).all()
    from rejo.config import settings

    st = settings()
    return {"events": [dict(e) for e in events],
            "spend_today": {c: round(u, 3) for c, u in spend},
            "budget": {"llm": st.llm_daily_budget_usd, "x": st.x_daily_budget_usd}}


async def _price_moves(tickers: list[str]) -> dict[str, float]:
    key = tuple(sorted(set(tickers)))
    if not key:
        return {}
    if (hit := _prices.get(key)) is not None:
        return hit
    from rejo.thesis.priced_in import _price_moves as pm

    try:
        moves = await asyncio.wait_for(asyncio.to_thread(pm, list(key), today()), timeout=20)
    except Exception:
        moves = {}
    return _prices.put(key, moves)

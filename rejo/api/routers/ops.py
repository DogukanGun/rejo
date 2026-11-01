"""Ops: source health, spend vs budget, stream status."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.routers.common import today
from rejo.config import settings
from rejo.db import get_session

router = APIRouter(prefix="/ops")


@router.get("/spend")
async def spend(days: int = Query(30, le=365), s: AsyncSession = Depends(get_session)):
    start = today() - timedelta(days=days - 1)
    rows = (await s.execute(text("SELECT day, category, usd, calls FROM spend WHERE day >= :s ORDER BY day"),
                            {"s": start})).mappings().all()
    claims = dict((await s.execute(text(
        "SELECT created_at::date, count(*) FROM claims WHERE created_at::date >= :s GROUP BY 1"), {"s": start})).all())
    days_out = []
    for i in range(days):
        d = start + timedelta(days=i)
        cats = {r["category"]: round(r["usd"], 4) for r in rows if r["day"] == d}
        days_out.append({"day": d, "by_category": cats, "total": round(sum(cats.values()), 4), "claims": claims.get(d, 0)})
    st = settings()
    mtd = sum(r["usd"] for r in rows if r["day"].month == today().month and r["day"].year == today().year)
    total_claims = sum(claims.values())
    total_usd = sum(r["usd"] for r in rows)
    return {"days": days_out, "budget": {"llm": st.llm_daily_budget_usd, "x": st.x_daily_budget_usd},
            "month_to_date": round(mtd, 2), "usd_per_claim": round(total_usd / total_claims, 5) if total_claims else None,
            "categories": sorted({r["category"] for r in rows})}


# Expected cadence (hours) before a source counts as stale.
CADENCE_H = {"X": 24, "Prediction markets": 26, "Hacker News": 6}


@router.get("/sources")
async def sources_health(channel: str = "", status: str = "", stale: bool = False, q: str = "",
                         s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""
        WITH r AS (
          SELECT source_id, count(*) runs, count(*) FILTER (WHERE status='error') errors,
                 sum(n_new) new_items, max(started_at) last_run
          FROM fetch_runs WHERE started_at > now() - interval '7 days' GROUP BY source_id),
        last AS (
          SELECT DISTINCT ON (source_id) source_id, status, error FROM fetch_runs ORDER BY source_id, started_at DESC),
        it AS (SELECT source_id, count(*) items, max(published_at) newest FROM items GROUP BY source_id),
        cl AS (SELECT source_id, count(*) claims FROM claims GROUP BY source_id)
        SELECT s.id, s.name, s.channel, coalesce(s.tier,'U') tier, s.resolve_status, s.access_method, s.auth,
               s.resolve_note, s.last_fetched_at, r.runs, r.errors, r.new_items, r.last_run, last.status last_status,
               last.error last_error, it.items, it.newest, cl.claims
        FROM sources s LEFT JOIN r ON r.source_id = s.id LEFT JOIN last ON last.source_id = s.id
        LEFT JOIN it ON it.source_id = s.id LEFT JOIN cl ON cl.source_id = s.id
        WHERE (:channel = '' OR s.channel = :channel) AND (:status = '' OR s.resolve_status = :status)
          AND (:q = '' OR s.name ILIKE :ql)
        ORDER BY s.channel, s.name"""), {"channel": channel, "status": status, "q": q, "ql": f"%{q}%"})).mappings().all()
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    out = []
    for r in rows:
        d = dict(r)
        cad = CADENCE_H.get(d["channel"], 48)
        d["stale"] = bool(d["resolve_status"] in ("resolved", "partial", "fallback")
                          and (d["last_fetched_at"] is None or now - d["last_fetched_at"] > timedelta(hours=cad)))
        d["error_rate"] = round(d["errors"] / d["runs"], 2) if d["runs"] else None
        if stale and not d["stale"]:
            continue
        out.append(d)
    return {"items": out, "total": len(out)}


@router.get("/streams")
async def streams(s: AsyncSession = Depends(get_session)):
    from rejo.stream import x_stream

    srcs = await x_stream.tracked()
    rules = x_stream.plan_rules(srcs)
    last = (await s.execute(text("""SELECT max(i.fetched_at) FROM items i JOIN sources s ON s.id = i.source_id
                                    WHERE s.channel = 'X' AND i.meta->>'via' = 'twitterapi.io stream'"""))).scalar()
    st = settings()
    from rejo.feeds.__main__ import status as feed_status

    return {"x": {"provider": "twitterapi" if st.twitterapi_key else ("xai" if st.xai_api_key else None),
                  "mode": st.x_mode, "accounts": len(srcs), "rules": len(rules),
                  "estimate": x_stream.cost_estimate(rules), "last_pushed_item": last},
            "feeds": await feed_status()}


@router.get("/sectors")
async def ops_sectors(s: AsyncSession = Depends(get_session)):
    """Ingestion by sector lane: items fetched and extracted, claims, and strong claims in the last 24h; spend today."""
    rows = (await s.execute(text("""
        SELECT coalesce(src.sector, CASE WHEN 'ai_stack' = ANY(src.themes) THEN 'AI stack (cross-sector)' ELSE 'General & macro' END) lane,
               count(*) FILTER (WHERE i.fetched_at > now() - interval '24 hours') fetched,
               count(*) FILTER (WHERE i.extracted_at > now() - interval '24 hours' AND i.extract_status = 'done') extracted,
               count(*) FILTER (WHERE i.extract_status = 'pending') pending
        FROM items i JOIN sources src ON src.id = i.source_id GROUP BY 1"""))).mappings().all()
    claims = dict((await s.execute(text("""SELECT x, count(*) FROM claims, unnest(sectors) x
        WHERE created_at > now() - interval '24 hours' GROUP BY 1"""))).all())
    strong = dict((await s.execute(text("""SELECT x, count(*) FROM claims, unnest(sectors) x
        WHERE created_at > now() - interval '24 hours' AND decision IN ('act','investigate') GROUP BY 1"""))).all())
    spend = await s.scalar(text("SELECT coalesce(sum(usd), 0) FROM llm_calls WHERE created_at >= date_trunc('day', now())"))
    return {"lanes": sorted([{**dict(r), "claims": claims.get(r["lane"], 0), "strong": strong.get(r["lane"], 0)} for r in rows],
                            key=lambda r: -r["fetched"]), "llm_usd_today": spend,
            "llm_budget": settings().llm_daily_budget_usd}

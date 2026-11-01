"""The covered universe: market map data, sectors, sparklines, and cached logos (with a monogram fallback)."""

from __future__ import annotations

import html
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.db import Entity, Source, get_session
from rejo.universe.logos import path_for

router = APIRouter()
SECTOR_COLOR = {
    "Information Technology": "#2a78d6", "Communication Services": "#6250d6", "Consumer Discretionary": "#e87ba4",
    "Consumer Staples": "#1baf7a", "Health Care": "#00a3a3", "Financials": "#0b6e4f", "Industrials": "#8c6d3f",
    "Energy": "#eb6834", "Materials": "#b5852a", "Utilities": "#eda100", "Real Estate": "#7a7f99",
}


def _monogram(label: str, color: str) -> Response:
    t = html.escape((label or "?")[:4].upper())
    fs = 34 if len(t) <= 2 else 26 if len(t) == 3 else 21
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96"><rect width="96" height="96" rx="22" fill="{color}"/>'
           f'<text x="48" y="50" dominant-baseline="middle" text-anchor="middle" font-family="Geist,Inter,Arial,sans-serif" '
           f'font-weight="700" font-size="{fs}" fill="#fff">{t}</text></svg>')
    # Short cache: a real logo fetched later must replace the placeholder within minutes, not a day.
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=600"})


def _file(p) -> Response:
    t = p.with_suffix(".type")
    return FileResponse(p, media_type=t.read_text() if t.exists() else "image/png", headers={"Cache-Control": "public, max-age=604800"})


@router.get("/logo/entity/{eid}")
async def entity_logo(eid: int, s: AsyncSession = Depends(get_session)):
    p = path_for("entity", str(eid))
    if p.exists():
        return _file(p)
    e = await s.get(Entity, eid)
    if not e:
        raise HTTPException(404)
    return _monogram((e.ticker or e.name).split(".")[0] if e.ticker else "".join(w[0] for w in e.name.split()[:2]),
                     SECTOR_COLOR.get(e.sector or "", "#7c819f"))


@router.get("/logo/source/{sid:path}")
async def source_logo(sid: str, s: AsyncSession = Depends(get_session)):
    p = path_for("source", sid)
    if p.exists():
        return _file(p)
    src = await s.get(Source, sid)
    return _monogram("".join(w[0] for w in (src.name if src else "?").split()[:2]), "#7c819f")


@router.get("/universe")
async def universe(sector: str | None = None, lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    """Every covered company with moves (1D/1M/YTD), size, evidence volume and the latest fundamentals/expectations."""
    rows = (await s.execute(text("""
        WITH px AS (
          SELECT ticker,
                 (array_agg(close ORDER BY day DESC))[1] last,
                 (array_agg(close ORDER BY day DESC))[2] prev,
                 (array_agg(close ORDER BY day DESC) FILTER (WHERE day <= current_date - 30))[1] m1,
                 (array_agg(close ORDER BY day ASC) FILTER (WHERE day >= date_trunc('year', current_date)))[1] ytd
          FROM price_daily WHERE day >= current_date - 400 GROUP BY ticker),
        ev AS (
          SELECT e.eid, count(*) n FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(eid)
          WHERE c.created_at > now() - interval '7 days' AND c.decision IN ('act','investigate') GROUP BY 1)
        SELECT en.id, en.name, en.ticker, en.sector, en.sub_industry, en.industry, en.stage, en.country, en.market_cap,
               px.last, px.last / NULLIF(px.prev, 0) - 1 d1, px.last / NULLIF(px.m1, 0) - 1 m1, px.last / NULLIF(px.ytd, 0) - 1 ytd,
               coalesce(ev.n, 0) evidence
        FROM entities en LEFT JOIN px ON px.ticker = en.ticker LEFT JOIN ev ON ev.eid = en.id
        WHERE en.in_universe AND (CAST(:sec AS text) IS NULL OR en.sector = :sec)
          AND (CAST(:lids AS int[]) IS NULL OR en.id = ANY(CAST(:lids AS int[])))
        ORDER BY en.market_cap DESC NULLS LAST"""), {"sec": sector, "lids": lens.ids})).mappings().all()
    fund = {}
    for r in (await s.execute(text("""SELECT DISTINCT ON (entity_id, metric_key) entity_id, metric_key, value FROM fundamentals
        WHERE metric_key IN ('revenue_growth','gross_margin') ORDER BY entity_id, metric_key, period_end DESC"""))).mappings().all():
        fund.setdefault(r["entity_id"], {})[r["metric_key"]] = r["value"]
    rev = {r["ticker"]: r["v"] for r in (await s.execute(text("""SELECT DISTINCT ON (ticker) ticker,
        (data->'consensus'->'0y'->>'eps_rev_30d')::float v FROM market_snapshots ORDER BY ticker, day DESC"""))).mappings().all()}
    return [{**dict(r), "revenue_growth": fund.get(r["id"], {}).get("revenue_growth"),
             "gross_margin": fund.get(r["id"], {}).get("gross_margin"), "eps_rev_30d": rev.get(r["ticker"]),
             "color": SECTOR_COLOR.get(r["sector"] or "")} for r in rows]


@router.get("/sectors")
async def sectors(lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    rows = await universe(None, lens, s)
    out: dict[str, dict] = {}
    for r in rows:
        k = r["sector"] or "Other"
        o = out.setdefault(k, {"sector": k, "color": SECTOR_COLOR.get(k), "n": 0, "market_cap": 0.0, "evidence": 0, "_w": 0.0, "_d1": 0.0, "_m1": 0.0})
        o["n"] += 1
        o["evidence"] += r["evidence"]
        mc = r["market_cap"] or 0
        o["market_cap"] += mc
        if r["d1"] is not None and mc:
            o["_w"] += mc
            o["_d1"] += mc * r["d1"]
            o["_m1"] += mc * (r["m1"] or 0)
    res = []
    for o in out.values():  # market-cap-weighted sector moves
        w, d1, m1 = o.pop("_w"), o.pop("_d1"), o.pop("_m1")
        o["d1"], o["m1"] = (d1 / w, m1 / w) if w else (None, None)
        res.append(o)
    return sorted(res, key=lambda x: -x["market_cap"])


@router.get("/spark")
async def sparks(tickers: str = Query(..., description="comma separated"), days: int = 90, s: AsyncSession = Depends(get_session)):
    """Closes for several tickers at once (sparklines in lists)."""
    tks = [t.strip().upper() for t in tickers.split(",") if t.strip()][:200]
    rows = (await s.execute(text("""SELECT ticker, array_agg(close ORDER BY day) closes FROM price_daily
        WHERE ticker = ANY(:t) AND day >= :d GROUP BY ticker"""), {"t": tks, "d": date.today() - timedelta(days=days)})).mappings().all()
    return {r["ticker"]: r["closes"] for r in rows}


@router.get("/prices-db/{ticker}")
async def price_history(ticker: str, days: int = 365, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("SELECT day, close, volume FROM price_daily WHERE ticker = :t AND day >= :d ORDER BY day"),
                            {"t": ticker.upper(), "d": date.today() - timedelta(days=days)})).mappings().all()
    return [{"date": str(r["day"]), "close": r["close"], "volume": r["volume"]} for r in rows]

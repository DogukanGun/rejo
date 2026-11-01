"""The numbers: per-company financials and expectations, a cross-sectional screen, and each thesis's measurable kill facts."""

from __future__ import annotations

import math
import statistics

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import get_visible
from rejo.api.lens import Lens, lens_dep
from rejo.db import Entity, Falsifier, Pillar, Thesis, get_session
from rejo.quant.units import normalise

router = APIRouter()
TABLE = ["revenue", "revenue_growth", "revenue_growth_qoq", "gross_margin", "operating_margin", "net_margin", "net_income",
         "eps_diluted", "rnd_intensity", "capex", "capex_intensity", "operating_cash_flow", "fcf", "fcf_margin",
         "inventory", "deferred_revenue", "purchase_obligations"]


async def _snap(s, ticker: str) -> dict | None:
    r = (await s.execute(text("SELECT data FROM market_snapshots WHERE ticker = :t ORDER BY day DESC LIMIT 1"), {"t": ticker})).first()
    return r[0] if r else None


@router.get("/quant/{ticker}")
async def company(ticker: str, quarters: int = 12, s: AsyncSession = Depends(get_session)):
    tk = ticker.upper()
    rows = (await s.execute(text("""SELECT metric_key, period_end, fiscal, value, unit, source, filed, claim_id FROM fundamentals
        WHERE ticker = :t ORDER BY period_end"""), {"t": tk})).mappings().all()
    if not rows:
        raise HTTPException(404, f"no fundamentals for {tk}")
    ends = sorted({r["period_end"] for r in rows if r["metric_key"] == "revenue"})[-quarters:]
    by = {(r["metric_key"], r["period_end"]): r for r in rows}
    unit = next((r["unit"] for r in rows if r["metric_key"] == "revenue"), "USD")
    table = [{"metric": m, "values": [{"end": e, "value": by[(m, e)]["value"], "claim_id": by[(m, e)]["claim_id"]} if (m, e) in by else None for e in ends]}
             for m in TABLE if any((m, e) in by for e in ends)]
    rev = [by[("revenue", e)]["value"] for e in ends if ("revenue", e) in by]
    snaps = (await s.execute(text("""SELECT day, data->'consensus'->'0q'->>'revenue_avg' rq, data->'consensus'->'0y'->>'eps_avg' ey,
        data->>'target_mean' tm, data->>'price' px, data->>'pe_forward' pe FROM market_snapshots WHERE ticker = :t ORDER BY day"""), {"t": tk})).mappings().all()
    return {"ticker": tk, "unit": unit, "source": rows[-1]["source"], "ends": ends,
            "fiscal": [by[("revenue", e)]["fiscal"] if ("revenue", e) in by else None for e in ends],
            "table": table, "ttm_revenue": sum(rev[-4:]) if len(rev) >= 4 else None,
            "snapshot": await _snap(s, tk), "history": [dict(r) for r in snaps]}


def _z(vals: list[float | None]) -> list[float | None]:
    xs = [v for v in vals if v is not None and not math.isnan(v)]
    if len(xs) < 3:
        return [None] * len(vals)
    mu, sd = statistics.mean(xs), statistics.pstdev(xs) or 1.0
    return [None if v is None else max(-3.0, min(3.0, (v - mu) / sd)) for v in vals]


@router.get("/screen")
async def screen(lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    """Every company in the lens on the same yardsticks: growth (and its acceleration), quality, expectations, value.
    Factor z-scores are computed within the lens, so a company is compared with its own industry's peers."""
    q = select(Entity.id, Entity.name, Entity.ticker, Entity.industry, Entity.sub_industry, Entity.sector).where(
        Entity.ticker.is_not(None), Entity.in_universe.is_(True))
    if not lens.all:
        q = q.where(Entity.id.in_(lens.ids or [-1]))
    ents = (await s.execute(q)).all()
    tks = [e[2] for e in ents]
    allf: dict[str, dict[str, list]] = {}
    for r in (await s.execute(text("""SELECT ticker, metric_key, period_end, value FROM fundamentals WHERE ticker = ANY(:t)
        AND metric_key IN ('revenue','revenue_growth','gross_margin','operating_margin','capex_intensity','fcf_margin','rnd_intensity')
        AND period = 'Q' ORDER BY ticker, period_end DESC"""), {"t": tks})).mappings().all():
        allf.setdefault(r["ticker"], {}).setdefault(r["metric_key"], []).append(r)
    snaps = dict((await s.execute(text("""SELECT DISTINCT ON (ticker) ticker, data FROM market_snapshots WHERE ticker = ANY(:t)
        ORDER BY ticker, day DESC"""), {"t": tks})).all())
    out = []
    for eid, name, tk, ind, sub, sec in ents:
        series = allf.get(tk, {})
        latest = {k: v[0]["value"] for k, v in series.items()}
        g = series.get("revenue_growth", [])
        gm = series.get("gross_margin", [])
        sn = snaps.get(tk) or {}
        c0q = (sn.get("consensus") or {}).get("0q") or {}
        c0y = (sn.get("consensus") or {}).get("0y") or {}
        out.append({
            "entity_id": eid, "name": name, "ticker": tk, "industry": ind, "sub_industry": sub, "sector": sec,
            "period_end": g[0]["period_end"] if g else None,
            "revenue_growth": latest.get("revenue_growth"),
            "growth_accel": (g[0]["value"] - g[1]["value"]) if len(g) >= 2 else None,
            "gross_margin": latest.get("gross_margin"),
            "gm_change_yoy": (gm[0]["value"] - gm[4]["value"]) if len(gm) >= 5 else None,
            "operating_margin": latest.get("operating_margin"), "capex_intensity": latest.get("capex_intensity"),
            "fcf_margin": latest.get("fcf_margin"), "rnd_intensity": latest.get("rnd_intensity"),
            "cons_growth_q": c0q.get("revenue_growth"), "eps_rev_30d": c0y.get("eps_rev_30d"), "eps_rev_90d": c0y.get("eps_rev_90d"),
            "target_upside": sn.get("target_upside"), "pe_forward": sn.get("pe_forward"), "ev_sales": sn.get("ev_sales"),
            "market_cap": sn.get("market_cap"), "next_earnings": sn.get("next_earnings"),
            "last_surprise": ((sn.get("surprises") or [{}])[-1] or {}).get("surprise"),
            "from_52w_high": (sn["price"] / sn["high_52w"] - 1) if sn.get("price") and sn.get("high_52w") else None,
        })
    # Composite factor scores (z-scored across the universe): what a PM screens on.
    # A negative P/E is a loss-maker, not a bargain: it carries no value signal.
    pos = {k: [(r[k] if not (k in ("pe_forward", "ev_sales") and (r[k] or 0) <= 0) else None) for r in out]
           for k in ("pe_forward", "ev_sales")}
    cols = {k: _z(pos[k] if k in pos else [r[k] for r in out]) for k in ("revenue_growth", "growth_accel", "gross_margin", "gm_change_yoy", "operating_margin",
                                                 "eps_rev_30d", "eps_rev_90d", "last_surprise", "target_upside", "pe_forward", "ev_sales")}
    def avg(*xs):
        v = [x for x in xs if x is not None]
        return round(sum(v) / len(v), 2) if v else None
    for i, r in enumerate(out):
        z = {k: v[i] for k, v in cols.items()}
        r["f_growth"] = avg(z["revenue_growth"], z["growth_accel"])
        r["f_quality"] = avg(z["gross_margin"], z["gm_change_yoy"], z["operating_margin"])
        r["f_expectations"] = avg(z["eps_rev_30d"], z["eps_rev_90d"], z["last_surprise"])
        r["f_value"] = avg(*(-x if x is not None else None for x in (z["pe_forward"], z["ev_sales"])))
    out.sort(key=lambda r: (r["f_growth"] is None, -(r["f_growth"] or 0)))
    return out


@router.get("/theses/{tid}/numbers")
async def thesis_numbers(tid: int, s: AsyncSession = Depends(get_session)):
    """Each kill fact and pillar against its latest measured value: what the numbers say right now."""
    t = await get_visible(s, tid)
    if not t:
        raise HTTPException(404)
    fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == tid))).all()
    pills = (await s.scalars(select(Pillar).where(Pillar.thesis_id == tid))).all()

    async def latest(metric: str | None, ents: list[int], threshold: float | None = None) -> dict | None:
        """Newest reading; reported numbers (SEC / market data) win over news extractions of the same metric."""
        if not metric:
            return None
        rows = (await s.execute(text("""SELECT c.id, c.value, c.unit, c.as_of, c.text, c.source_id FROM claims c
            WHERE (c.metric = :m OR c.metric_key = :m) AND c.value IS NOT NULL AND c.superseded_by IS NULL
              AND c.status IS DISTINCT FROM 'unverified'
              AND (cardinality(CAST(:e AS int[])) = 0 OR c.entity_ids && CAST(:e AS int[]))
            ORDER BY (c.source_id IN ('rejo:sec-xbrl', 'rejo:market-data')) DESC, c.as_of DESC, c.id DESC LIMIT 1"""),
            {"m": metric, "e": ents})).mappings().first()
        if not rows:
            return None
        r = dict(rows)
        r["value"], r["scale_note"] = normalise(r["value"], r["unit"], threshold)
        return r

    items = []
    for f in fals:
        r = await latest(f.metric, f.entity_ids or [], f.threshold)
        dist = None
        if r and f.threshold is not None and f.comparator:
            dist = (r["value"] - f.threshold) / (abs(f.threshold) or 1)
        hit = None
        if r and f.threshold is not None and f.comparator in ("<", "<=", ">", ">=", "=="):
            v, th = r["value"], f.threshold
            hit = {"<": v < th, "<=": v <= th, ">": v > th, ">=": v >= th, "==": v == th}[f.comparator]
        items.append({"kind": "kill_fact", "id": f.id, "text": f.description, "metric": f.metric, "comparator": f.comparator,
                      "threshold": f.threshold, "effect": f.effect, "status": f.status, "reading": r, "distance": dist, "would_trigger": hit})
    for p in pills:
        r = await latest(p.metric_key, p.entity_ids or [])
        items.append({"kind": "pillar", "id": p.id, "text": p.text, "metric": p.metric_key, "p": p.p, "reading": r})
    measured = sum(1 for i in items if i["reading"])
    return {"thesis_id": tid, "items": items, "measured": measured, "total": len(items)}

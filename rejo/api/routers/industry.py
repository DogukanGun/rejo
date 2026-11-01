"""Industries and the lens: the coverage tree with live counts, the stored lens, and one industry's front page."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import oid, uid
from rejo.thesis.access import VISIBLE_SQL
from rejo.api.lens import Lens, lens_dep, parse, resolve, stored, to_param
from rejo.db import UserPref, get_session
from rejo.industry.chains import BY_SLUG, INDUSTRIES, stage_index, tree

router = APIRouter()


@router.get("/industries")
async def industries(s: AsyncSession = Depends(get_session)):
    """sector -> industries -> sub-industries, each with companies, top names, evidence this week, live theses."""
    ents = (await s.execute(text("""SELECT id, name, ticker, sector, sub_industry, industry, market_cap FROM entities
        WHERE in_universe ORDER BY market_cap DESC NULLS LAST"""))).mappings().all()
    ev = dict((await s.execute(text("""SELECT x, count(*) FROM claims, unnest(industries) x
        WHERE created_at > now() - interval '7 days' AND decision IN ('act','investigate') GROUP BY 1"""))).all())
    ev_all = dict((await s.execute(text("SELECT x, count(*) FROM claims, unnest(industries) x GROUP BY 1"))).all())
    th = dict((await s.execute(text("""
        SELECT e.industry, count(DISTINCT t.id) FROM theses t JOIN thesis_claims tc ON tc.thesis_id = t.id
        JOIN claims c ON c.id = tc.claim_id JOIN entities e ON e.id = ANY(c.entity_ids)
        WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review') AND e.industry IS NOT NULL
          AND """ + VISIBLE_SQL + """ GROUP BY 1"""), {"uid": uid(), "oid": oid()})).all())
    by_ind: dict[str, list] = {}
    by_sub: dict[str, int] = {}
    for e in ents:
        by_ind.setdefault(e["industry"], []).append(e)
        by_sub[e["sub_industry"]] = by_sub.get(e["sub_industry"], 0) + 1
    out = tree()
    for sec in out:
        for ind in sec["industries"]:
            es = by_ind.get(ind["slug"], [])
            ind.update({"companies": len(es), "market_cap": sum(e["market_cap"] or 0 for e in es),
                        "top": [{"id": e["id"], "name": e["name"], "ticker": e["ticker"]} for e in es[:6]],
                        "evidence_7d": ev.get(ind["slug"], 0), "evidence": ev_all.get(ind["slug"], 0), "theses": th.get(ind["slug"], 0),
                        "subs": [{"name": x, "companies": by_sub.get(x, 0)} for x in ind["subs"] if by_sub.get(x)]})
        sec["companies"] = sum(i["companies"] for i in sec["industries"])
    return {"sectors": out}


class LensIn(BaseModel):
    industries: list[str] = []
    sectors: list[str] = []
    subs: list[str] = []


@router.get("/prefs")
async def prefs(s: AsyncSession = Depends(get_session)):
    raw = await stored(s)
    lens = await resolve(s, raw)
    return {"lens": {**lens.as_dict(), "param": raw, "set": raw is not None}}


@router.put("/prefs/lens")
async def set_lens(body: LensIn, s: AsyncSession = Depends(get_session)):
    bad = [i for i in body.industries if i not in BY_SLUG]
    if bad:
        raise HTTPException(400, f"unknown industries: {bad}")
    param = to_param(body.industries, body.sectors, body.subs)
    from rejo.auth import oid, uid

    stmt = insert(UserPref).values(user_id=uid(), key="lens", value={"param": param})
    await s.execute(stmt.on_conflict_do_update(index_elements=["user_id", "key"], set_={"value": stmt.excluded.value, "updated_at": text("now()")}))
    await s.commit()
    lens = await resolve(s, param)
    return {"lens": {**lens.as_dict(), "param": param, "set": True}}


@router.get("/lens")
async def lens_info(lens: Lens = Depends(lens_dep)):
    return lens.as_dict()


@router.get("/industry/{slug}")
async def industry_home(slug: str, s: AsyncSession = Depends(get_session)):
    """One industry's front page: the value chain with its companies at each stage, KPIs, and what is moving."""
    ind = BY_SLUG.get(slug)
    if not ind:
        raise HTTPException(404, "no such industry")
    ents = (await s.execute(text("""
        SELECT e.id, e.name, e.ticker, e.sub_industry, e.stage, e.market_cap, e.country,
               (SELECT count(*) FROM claims c WHERE e.id = ANY(c.entity_ids) AND c.created_at > now() - interval '7 days'
                  AND c.decision IN ('act','investigate')) activity
        FROM entities e WHERE e.in_universe AND e.industry = :i ORDER BY e.market_cap DESC NULLS LAST"""), {"i": slug})).mappings().all()
    ids = [e["id"] for e in ents]
    tks = [e["ticker"] for e in ents if e["ticker"]]
    chg = dict((await s.execute(text("""
        SELECT ticker, (array_agg(close ORDER BY day DESC))[1] / NULLIF((array_agg(close ORDER BY day ASC))[1], 0) - 1
        FROM price_daily WHERE day > current_date - 30 AND ticker = ANY(:t) GROUP BY 1"""), {"t": tks})).all())
    stages = [{"stage": st, "companies": []} for st in ind.stages]
    for e in ents:
        i = stage_index(ind, e["stage"])
        if i < len(stages):
            stages[i]["companies"].append({**dict(e), "chg_30d": chg.get(e["ticker"])})
    # KPI board: the latest reported quarter's key metrics across the industry.
    kpis = (await s.execute(text("""
        SELECT DISTINCT ON (f.ticker, f.metric_key) f.ticker, f.entity_id, f.metric_key, f.value, f.period_end
        FROM fundamentals f WHERE f.ticker = ANY(:t) AND f.metric_key IN ('revenue_growth','gross_margin','operating_margin','fcf_margin','capex_intensity')
        ORDER BY f.ticker, f.metric_key, f.period_end DESC"""), {"t": tks})).mappings().all()
    board: dict[str, dict] = {}
    for k in kpis:
        board.setdefault(k["ticker"], {"ticker": k["ticker"], "entity_id": k["entity_id"]})[k["metric_key"]] = k["value"]
    claims = (await s.execute(text("""
        SELECT c.id, c.text, c.score, c.decision, c.stage, c.kpi, c.as_of, c.entity_ids, src.name src_name
        FROM claims c JOIN sources src ON src.id = c.source_id
        WHERE :i = ANY(c.industries) AND c.decision IN ('act','investigate') AND c.created_at > now() - interval '14 days'
          AND c.source_id NOT IN ('rejo:sec-xbrl','rejo:market-data')
        ORDER BY c.score DESC NULLS LAST, c.created_at DESC LIMIT 20"""), {"i": slug})).mappings().all()
    gaps = (await s.execute(text("""
        SELECT DISTINCT ON (c.entity_id) c.entity_id, c.ticker, c.quarter, c.gap, c.z, c.implied, c.consensus, c.backtest->>'beats_naive' hit
        FROM channel_checks c WHERE c.entity_id = ANY(:e) AND c.status = 'ok' ORDER BY c.entity_id, c.as_of DESC"""), {"e": ids})).mappings().all()
    prints = (await s.execute(text("""
        SELECT DISTINCT ON (m.ticker) e.id entity_id, e.ticker, e.name, (m.data->>'next_earnings') report_date
        FROM market_snapshots m JOIN entities e ON e.ticker = m.ticker
        WHERE e.id = ANY(:e) AND (m.data->>'next_earnings')::date BETWEEN current_date - 2 AND current_date + 42
        ORDER BY m.ticker, m.day DESC"""), {"e": ids})).mappings().all()
    theses = (await s.execute(text("""
        SELECT DISTINCT t.id, t.title, t.p, t.stance, t.status, t.author FROM theses t
        JOIN thesis_claims tc ON tc.thesis_id = t.id JOIN claims c ON c.id = tc.claim_id
        WHERE c.entity_ids && CAST(:e AS int[]) AND t.superseded_by IS NULL AND t.status IN ('active','needs_review')
          AND """ + VISIBLE_SQL + """ LIMIT 12"""), {"e": ids, "uid": uid(), "oid": oid()})).mappings().all()
    return {"industry": {"slug": ind.slug, "name": ind.name, "sector": ind.sector, "stages": list(ind.stages), "kpis": list(ind.kpis),
                         "blurb": ind.blurb, "subs": sorted(ind.subs)},
            "stages": stages, "board": sorted(board.values(), key=lambda r: -(r.get("revenue_growth") or -9)),
            "claims": [dict(c) for c in claims],
            "gaps": sorted([dict(g) for g in gaps], key=lambda g: -abs(g["z"] or 0))[:10],
            "prints": sorted([dict(p) for p in prints], key=lambda p: p["report_date"]),
            "theses": [dict(t) for t in theses]}

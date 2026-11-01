"""Ripple radar + truth machine read APIs."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import VISIBLE_SQL
from rejo.api.lens import Lens, lens_dep
from rejo.auth import oid, uid
from rejo.db import get_session
from rejo.notes.store import edge_key

router = APIRouter()
_DEP = re.compile(r"## How they depend on each other\n(.+?)\n", re.S)


@lru_cache(maxsize=4096)
def _depends(path: str | None, version: int | None) -> str | None:
    """The 'How they depend' line of a connection note (cached per note version)."""
    if not path:
        return None
    try:
        m = _DEP.search(Path(path).read_text())
    except OSError:
        return None
    return m.group(1).strip()[:400] if m else None


@router.get("/ripples")
async def ripples(entity: int | None = None, hours: int = Query(24 * 7, le=24 * 60), min_strength: float = 0.35,
                  limit: int = Query(200, le=1000), lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""
        SELECT r.id, r.claim_id, r.sign, r.strength, r.lag_days, r.lag_corr, r.explanation, r.created_at,
               r.from_entity, ef.name from_name, r.to_entity, et.name to_name, et.ticker to_ticker, l.kind,
               c.text, c.as_of, c.decision, c.status, src.name src_name
        FROM ripples r JOIN entities ef ON ef.id = r.from_entity JOIN entities et ON et.id = r.to_entity
        JOIN entity_links l ON l.id = r.link_id JOIN claims c ON c.id = r.claim_id JOIN sources src ON src.id = c.source_id
        WHERE r.created_at > now() - make_interval(hours => :h) AND r.strength >= :ms
          AND (CAST(:e AS int) IS NULL OR r.to_entity = :e OR r.from_entity = :e)
          AND (CAST(:lids AS int[]) IS NULL OR r.to_entity = ANY(CAST(:lids AS int[])))
        ORDER BY r.strength DESC LIMIT :l"""), {"h": hours, "ms": min_strength, "e": entity, "l": limit, "lids": lens.ids})).mappings().all()
    by: dict[int, dict] = {}
    for r in rows:
        g = by.setdefault(r["to_entity"], {"entity_id": r["to_entity"], "name": r["to_name"], "ticker": r["to_ticker"],
                                           "net": 0, "n": 0, "items": []})
        g["net"] += r["sign"] * r["strength"]
        g["n"] += 1
        g["items"].append(dict(r))
    groups = sorted(by.values(), key=lambda g: -sum(i["strength"] for i in g["items"]))
    return {"groups": groups, "total": len(rows)}


@router.get("/entities/{eid}/links")
async def entity_links(eid: int, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""
        SELECT l.id, l.kind, l.weight, l.origin, l.note, l.src, l.dst, es.name src_name, ed.name dst_name,
               es.ticker src_ticker, ed.ticker dst_ticker, ll.best_lag, ll.corr, ll.corr_lag0
        FROM entity_links l JOIN entities es ON es.id = l.src JOIN entities ed ON ed.id = l.dst
        LEFT JOIN lead_lag ll ON ll.leader = es.ticker AND ll.follower = ed.ticker
        WHERE (l.src = :e OR l.dst = :e) AND l.kind <> 'peer' ORDER BY l.weight DESC"""), {"e": eid})).mappings().all()
    out = {"suppliers": [], "customers": [], "competitors": [], "partners": []}
    seen = set()
    for r in rows:
        if r["kind"] == "supplier_of":
            if r["dst"] == eid:
                out["suppliers"].append({"id": r["src"], "name": r["src_name"], "ticker": r["src_ticker"], "weight": r["weight"], "note": r["note"],
                                         "lag": r["best_lag"], "corr": r["corr"], "corr0": r["corr_lag0"]})
            else:
                out["customers"].append({"id": r["dst"], "name": r["dst_name"], "ticker": r["dst_ticker"], "weight": r["weight"], "note": r["note"],
                                         "lag": r["best_lag"], "corr": r["corr"], "corr0": r["corr_lag0"]})
        else:
            other = r["dst"] if r["src"] == eid else r["src"]
            key = (r["kind"], other)
            if key in seen:
                continue
            seen.add(key)
            name = r["dst_name"] if r["src"] == eid else r["src_name"]
            out["competitors" if r["kind"] == "competitor_of" else "partners"].append({"id": other, "name": name, "weight": r["weight"]})
    return out


@router.get("/filing-diffs")
async def filing_diffs(ticker: str | None = None, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""
        SELECT id, ticker, form, section, filed, prev_filed, similarity, added, removed, item_id, created_at FROM filing_diffs
        WHERE CAST(:t AS text) IS NULL OR ticker = :t ORDER BY similarity"""), {"t": ticker.upper() if ticker else None})).mappings().all()
    return [dict(r) | {"added": r["added"][:12], "removed": r["removed"][:8], "n_added": len(r["added"]), "n_removed": len(r["removed"])} for r in rows]


@router.get("/truth/summary")
async def truth_summary(s: AsyncSession = Depends(get_session)):
    status = dict((await s.execute(text("SELECT coalesce(status,'unchecked'), count(*) FROM claims GROUP BY 1"))).all())
    contra = (await s.execute(text("""
        SELECT x.id, x.detail, x.created_at, a.id a_id, a.text a_text, sa.name a_src, a.as_of a_as_of,
               b.id b_id, b.text b_text, sb.name b_src, b.as_of b_as_of
        FROM contradictions x JOIN claims a ON a.id = x.claim_a JOIN claims b ON b.id = x.claim_b
        JOIN sources sa ON sa.id = a.source_id JOIN sources sb ON sb.id = b.source_id
        WHERE NOT x.resolved ORDER BY x.created_at DESC LIMIT 60"""))).mappings().all()
    rel = (await s.execute(text("""
        SELECT s.id, s.name, s.channel, coalesce(s.tier,'U') tier, r.reliability, r.corroborated, r.contradicted, r.unverified
        FROM source_reliability r JOIN sources s ON s.id = r.source_id
        WHERE r.corroborated + r.contradicted + r.unverified >= 3 ORDER BY r.reliability DESC"""))).mappings().all()
    audit = (await s.execute(text("""
        SELECT count(*) calls, count(*) FILTER (WHERE cached) cached, count(*) FILTER (WHERE error IS NOT NULL) errors,
               coalesce(sum(usd), 0) usd FROM llm_calls"""))).mappings().one()
    by_purpose = (await s.execute(text("SELECT purpose, count(*) n, coalesce(sum(usd),0) usd FROM llm_calls GROUP BY 1 ORDER BY 2 DESC"))).mappings().all()
    from rejo.autothesis.backfill import provisional
    from rejo.beliefs.ledger import calibration

    return {"status": status, "contradictions": [dict(r) for r in contra], "reliability_top": [dict(r) for r in rel[:12]],
            "reliability_bottom": [dict(r) for r in rel[-12:][::-1]], "llm": dict(audit), "llm_by_purpose": [dict(r) for r in by_purpose],
            "calibration": await calibration(), "provisional": await provisional()}


@router.get("/supply-chain")
async def supply_chain(peers: bool = False, proposed: bool = False, private: bool = False, days: int = 7, lens: Lens = Depends(lens_dep),
                       s: AsyncSession = Depends(get_session)):
    """The AI-stack economic-link graph: nodes with live signal (evidence, read-across, fundamentals, expectations),
    edges with link kind, strength, price lead-lag and recent read-across. `depth` places each company in the chain
    (equipment -> foundry/memory -> chips -> clouds -> labs) for a flow layout."""
    kinds = ("supplier_of", "competitor_of", "partner_of") + (("peer",) if peers else ())
    links = (await s.execute(text("""
        SELECT l.id, l.src, l.dst, l.kind, l.weight, l.note, l.origin, ll.best_lag, ll.corr, ll.corr_lag0
        FROM entity_links l JOIN entities es ON es.id = l.src JOIN entities ed ON ed.id = l.dst
        LEFT JOIN lead_lag ll ON ll.leader = es.ticker AND ll.follower = ed.ticker
        WHERE l.kind = ANY(:k) AND (:p OR l.origin <> 'proposed')
          AND (:priv OR (es.in_universe AND ed.in_universe) OR l.origin NOT IN ('research'))
          AND (CAST(:lids AS int[]) IS NULL OR l.src = ANY(CAST(:lids AS int[])) OR l.dst = ANY(CAST(:lids AS int[])))"""),
        {"k": list(kinds), "p": proposed, "priv": private, "lids": lens.ids})).mappings().all()
    ids = sorted({r["src"] for r in links} | {r["dst"] for r in links})
    if not ids:
        return {"nodes": [], "edges": []}
    ents = {r["id"]: r for r in (await s.execute(text("""SELECT id, name, ticker, kind, sector, market_cap, industry, stage, in_universe
        FROM entities WHERE id = ANY(:i)"""), {"i": ids})).mappings().all()}
    act = dict((await s.execute(text("""
        SELECT e.eid, count(*) FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(eid)
        WHERE e.eid = ANY(:i) AND c.decision IN ('act','investigate') AND c.created_at > now() - make_interval(days => :d)
        GROUP BY 1"""), {"i": ids, "d": days})).all())
    layer = {eid: l for eid, l in (await s.execute(text("""
        SELECT DISTINCT ON (eid) eid, l FROM (
          SELECT e.eid, unnest(c.layers) l, count(*) n FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) e(eid)
          WHERE e.eid = ANY(:i) GROUP BY 1, 2) x ORDER BY eid, n DESC"""), {"i": ids})).all()}
    rip_in = {r["to_entity"]: r for r in (await s.execute(text("""
        SELECT to_entity, count(*) n, sum(sign * strength) net FROM ripples
        WHERE created_at > now() - make_interval(days => :d) GROUP BY 1"""), {"d": days})).mappings().all()}
    rip_edge = {(r["from_entity"], r["to_entity"]): r for r in (await s.execute(text("""
        SELECT from_entity, to_entity, count(*) n, sum(sign * strength) net FROM ripples
        WHERE created_at > now() - make_interval(days => :d) GROUP BY 1, 2"""), {"d": days})).mappings().all()}
    fund = {}
    for r in (await s.execute(text("""
        SELECT DISTINCT ON (entity_id, metric_key) entity_id, metric_key, value FROM fundamentals
        WHERE entity_id = ANY(:i) AND metric_key IN ('revenue_growth','gross_margin','operating_margin','revenue')
        ORDER BY entity_id, metric_key, period_end DESC"""), {"i": ids})).mappings().all():
        fund.setdefault(r["entity_id"], {})[r["metric_key"]] = r["value"]
    snaps = {r["ticker"]: r["data"] for r in (await s.execute(text("""
        SELECT DISTINCT ON (ticker) ticker, data FROM market_snapshots ORDER BY ticker, day DESC"""))).mappings().all()}
    covered = {eid for (eid,) in (await s.execute(text("""
        SELECT DISTINCT unnest(f.entity_ids) FROM falsifiers f JOIN theses t ON t.id = f.thesis_id
        WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review') AND """ + VISIBLE_SQL + """
        UNION SELECT DISTINCT unnest(p.entity_ids) FROM pillars p JOIN theses t ON t.id = p.thesis_id
        WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review') AND """ + VISIBLE_SQL), {"uid": uid(), "oid": oid()})).all()}
    watched = {eid for (eid,) in (await s.execute(text("""SELECT DISTINCT we.entity_id FROM watchlist_entities we
        JOIN watchlists w ON w.id = we.watchlist_id WHERE w.user_id = :u"""), {"u": uid()})).all()}
    chg = {t: v for t, v in (await s.execute(text("""
        SELECT ticker, (array_agg(close ORDER BY day DESC))[1] / NULLIF((array_agg(close ORDER BY day ASC))[1], 0) - 1
        FROM price_daily WHERE day > current_date - 30 AND ticker = ANY(:t) GROUP BY 1"""),
        {"t": [e["ticker"] for e in ents.values() if e["ticker"]]})).all()}
    # Living notes: company headlines on nodes, connection headlines + who-depends on edges (shown on hover).
    ent_head = dict((await s.execute(text("SELECT entity_id, headline FROM notes WHERE kind = 'entity' AND entity_id = ANY(:i)"), {"i": ids})).all())
    edge_notes = {(r["src_id"], r["dst_id"], r["link_kind"]): r for r in (await s.execute(text("""
        SELECT src_id, dst_id, link_kind, headline, basis, version, path FROM notes WHERE kind = 'edge'"""))).mappings().all()}
    # Evidence: claims naming both ends of a link in the last 90 days.
    ev = dict((await s.execute(text("""
        SELECT l.id, count(c.id) FROM entity_links l
        JOIN claims c ON c.entity_ids @> ARRAY[l.src, l.dst] AND c.created_at > now() - interval '90 days'
        WHERE l.kind = ANY(:k) GROUP BY 1"""), {"k": list(kinds)})).all())

    # Depth in the supply chain: longest supplier path into the node (cycles guarded).
    ups: dict[int, set[int]] = {}
    for r in links:
        if r["kind"] == "supplier_of":
            ups.setdefault(r["dst"], set()).add(r["src"])
    depth: dict[int, int] = {}

    def d(n: int, stack: frozenset = frozenset()) -> int:
        if n in depth:
            return depth[n]
        if n in stack:
            return 0
        v = 1 + max((d(u, stack | {n}) for u in ups.get(n, ())), default=-1)
        depth[n] = v
        return v

    for n in ids:
        d(n)
    nodes = []
    for n in ids:
        e = ents[n]
        sn = snaps.get(e["ticker"] or "", {})
        ri = rip_in.get(n) or {}
        nodes.append({"id": str(n), "entity_id": n, "label": e["ticker"] or e["name"], "name": e["name"], "kind": e["kind"],
                      "sector": e["sector"], "market_cap": e["market_cap"],
                      "ticker": e["ticker"], "layer": layer.get(n), "depth": depth.get(n, 0), "activity": act.get(n, 0),
                      "ripples_in": ri.get("n", 0), "ripple_net": round(float(ri.get("net") or 0), 2),
                      "revenue_growth": fund.get(n, {}).get("revenue_growth"), "gross_margin": fund.get(n, {}).get("gross_margin"),
                      "revenue": fund.get(n, {}).get("revenue"),
                      "pe_forward": sn.get("pe_forward"), "target_upside": sn.get("target_upside"),
                      "eps_rev_30d": ((sn.get("consensus") or {}).get("0y") or {}).get("eps_rev_30d"),
                      "next_earnings": sn.get("next_earnings"), "in_thesis": n in covered, "watched": n in watched,
                      "price_chg_30d": chg.get(e["ticker"]), "headline": ent_head.get(n),
                      "industry": e["industry"], "stage": e["stage"], "outside": not lens.has(n), "private": not e["in_universe"]})
    edges, seen = [], set()
    for r in links:
        a, b = r["src"], r["dst"]
        if r["kind"] != "supplier_of":
            key = (r["kind"], min(a, b), max(a, b))
            if key in seen:
                continue
            seen.add(key)
        re_ = rip_edge.get((a, b)) or {}
        _, na, nb = edge_key(a, b, r["kind"])
        nt = edge_notes.get((na, nb, r["kind"])) or {}
        edges.append({"id": f"l{r['id']}", "source": str(a), "target": str(b), "kind": r["kind"], "weight": r["weight"],
                      "note": r["note"], "origin": r["origin"], "lag": r["best_lag"], "corr": r["corr"], "corr0": r["corr_lag0"],
                      "ripples": re_.get("n", 0), "ripple_net": round(float(re_.get("net") or 0), 2),
                      "headline": nt.get("headline"), "basis": nt.get("basis"), "note_version": nt.get("version"),
                      "depends": _depends(nt.get("path"), nt.get("version")),
                      "evidence": ev.get(r["id"], 0)})
    from rejo.industry.chains import BY_SLUG, stage_index

    one = BY_SLUG.get(lens.industries[0]) if len(lens.industries) == 1 and not lens.subs and not lens.sectors else None
    for n in nodes:  # stage position within the node's own industry (flow layout + stage colouring)
        ind = BY_SLUG.get(n["industry"] or "")
        n["stage_idx"] = stage_index(ind, n["stage"]) if ind else None
        n["stage_n"] = len(ind.stages) if ind else None
    return {"nodes": nodes, "edges": edges, "days": days, "lens": lens.as_dict(),
            "stages": list(one.stages) if one else None}


@router.get("/supply-chain/edge")
async def supply_edge(a: int, b: int, kind: str | None = None, s: AsyncSession = Depends(get_session)):
    """Everything behind one connection: the link, price lead-lag, read-across both ways and the claims naming both."""
    link = (await s.execute(text("""
        SELECT l.id, l.src, l.dst, l.kind, l.weight, l.note, l.origin, ll.best_lag, ll.corr, ll.corr_lag0,
               es.name src_name, es.ticker src_ticker, ed.name dst_name, ed.ticker dst_ticker
        FROM entity_links l JOIN entities es ON es.id = l.src JOIN entities ed ON ed.id = l.dst
        LEFT JOIN lead_lag ll ON ll.leader = es.ticker AND ll.follower = ed.ticker
        WHERE ((l.src = :a AND l.dst = :b) OR (l.src = :b AND l.dst = :a)) AND (CAST(:k AS text) IS NULL OR l.kind = :k)
        ORDER BY l.weight DESC NULLS LAST LIMIT 1"""), {"a": a, "b": b, "k": kind})).mappings().first()
    if not link:
        raise HTTPException(404, "no such connection")
    claims = (await s.execute(text("""
        SELECT c.id, c.text, c.as_of, c.decision, c.status, c.score, src.name src_name, i.url, i.title
        FROM claims c JOIN sources src ON src.id = c.source_id JOIN items i ON i.id = c.item_id
        WHERE c.entity_ids @> ARRAY[CAST(:a AS int), CAST(:b AS int)] ORDER BY c.as_of DESC NULLS LAST, c.score DESC NULLS LAST LIMIT 25"""),
        {"a": a, "b": b})).mappings().all()
    rips = (await s.execute(text("""
        SELECT r.id, r.from_entity, r.to_entity, r.sign, r.strength, r.explanation, r.created_at, c.text
        FROM ripples r JOIN claims c ON c.id = r.claim_id
        WHERE (r.from_entity = :a AND r.to_entity = :b) OR (r.from_entity = :b AND r.to_entity = :a)
        ORDER BY r.created_at DESC LIMIT 15"""), {"a": a, "b": b})).mappings().all()
    return {"link": dict(link), "claims": [dict(c) for c in claims], "ripples": [dict(r) for r in rips]}

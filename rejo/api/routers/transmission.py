"""Transmission Desk + Book X-ray API."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.auth import oid, uid
from rejo.db import get_session
from rejo.transmission import book, gap, graph

router = APIRouter()
_graph: dict = {"g": None}


async def _g(disclosed_only: bool = False):
    k = "d" if disclosed_only else "g"
    if _graph.get(k) is None:
        _graph[k] = await graph.load(include_proposed=not disclosed_only, disclosed_only=disclosed_only)
    return _graph[k]


def invalidate_graph() -> None:
    _graph.clear()


IMPACT = """SELECT i.id, i.event_id, i.target_id, t.name target_name, t.ticker target_ticker, t.sector target_sector,
       i.exposure, i.hops, i.link_class, i.paths, i.expected, i.expected_drift, i.realized, i.gap, i.gap_z, i.consensus_rev,
       i.next_report, i.hedge, i.status, i.outcome,
       e.day, e.kind, e.title, e.shock, e.claim_id, e.entity_id source_id, s.name source_name, s.ticker source_ticker, e.meta
FROM transmission_impacts i JOIN transmission_events e ON e.id = i.event_id
JOIN entities t ON t.id = i.target_id JOIN entities s ON s.id = e.entity_id"""


def _row(r) -> dict:
    d = dict(r)
    for k in ("day", "next_report"):
        d[k] = str(d[k]) if d[k] else None
    return d


@router.get("/transmission/desk")
async def desk(book_only: bool = False, kind: str | None = None, limit: int = Query(120, le=400),
               lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    held = {r[0]: r[1] for r in (await s.execute(text("SELECT entity_id, side FROM book_positions WHERE user_id = :u"), {"u": uid()})).all()}
    rows = (await s.execute(text(IMPACT + """
        WHERE i.status IN ('open','scenario') AND (CAST(:k AS text) IS NULL OR e.kind = :k)
          AND (CAST(:lids AS int[]) IS NULL OR i.target_id = ANY(CAST(:lids AS int[])) OR e.entity_id = ANY(CAST(:lids AS int[])))
          AND (NOT :bo OR i.target_id = ANY(CAST(:held AS int[])))
        ORDER BY (i.status = 'open') DESC, (i.target_id = ANY(CAST(:held AS int[]))) DESC, abs(coalesce(i.gap, i.expected)) DESC LIMIT :n"""),
        {"k": kind, "lids": lens.ids, "bo": book_only, "held": list(held) or [-1], "n": limit})).mappings().all()
    items = [{**_row(r), "in_book": held.get(r["target_id"])} for r in rows]
    # Group by event for the page; the open gaps (live, unpriced) lead, the scenarios (upcoming prints) follow.
    events: dict[int, dict] = {}
    for it in items:
        ev = events.setdefault(it["event_id"], {"event_id": it["event_id"], "day": it["day"], "kind": it["kind"], "title": it["title"],
                                                 "shock": it["shock"], "source_id": it["source_id"], "source_name": it["source_name"],
                                                 "source_ticker": it["source_ticker"], "claim_id": it["claim_id"], "meta": it["meta"], "impacts": []})
        ev["impacts"].append(it)
    cal = (await s.execute(text('SELECT link_class, "window", beta, se, n, oos_beta, oos_se, oos_n, tradable FROM transmission_calibration ORDER BY 1, 2'))).mappings().all()
    counts = dict((await s.execute(text("SELECT status, count(*) FROM transmission_impacts GROUP BY 1"))).all())
    return {"events": sorted(events.values(), key=lambda e: (e["kind"] == "upcoming", -max(abs(x["gap"] or x["expected"] or 0) for x in e["impacts"]))),
            "track_record": await gap.track_record(), "calibration": [dict(c) for c in cal], "counts": counts, "lens": lens.as_dict()}


@router.get("/transmission/company/{eid}")
async def company(eid: int, s: AsyncSession = Depends(get_session)):
    """What flows into this company: recent and upcoming events at linked companies, with the expected effect here."""
    rows = (await s.execute(text(IMPACT + " WHERE i.target_id = :e ORDER BY e.day DESC, abs(i.expected) DESC LIMIT 60"), {"e": eid})).mappings().all()
    out_rows = (await s.execute(text(IMPACT + " WHERE e.entity_id = :e AND i.status IN ('open','scenario','priced') ORDER BY e.day DESC, abs(i.expected) DESC LIMIT 40"),
                                {"e": eid})).mappings().all()
    return {"incoming": [_row(r) for r in rows], "outgoing": [_row(r) for r in out_rows]}


@router.get("/book")
async def get_book(name: str = "main"):
    return {"positions": await book.positions(name)}


@router.put("/book/positions")
async def put_positions(body: dict = Body(...), name: str = "main"):
    """{"rows": [{ticker, weight, side?, note?}]} or {"csv": "ticker,weight,side\\n..."}; replaces the manual positions."""
    rows = body.get("rows") or (book.parse_csv(body["csv"]) if body.get("csv") else None)
    if rows is None:
        raise HTTPException(400, "send rows or csv")
    res = await book.save(rows, name)
    if body.get("import_theses"):
        res["from_theses"] = await book.import_decisions(name)
    return res


@router.get("/book/xray")
async def xray(name: str = "main", disclosed_only: bool = False, s: AsyncSession = Depends(get_session)):
    """disclosed_only: only links someone stated and we confirmed on the page. Both views report their gross exposure
    to the top drivers so the share resting on inferred links is visible."""
    from rejo.thesis.access import VISIBLE_SQL

    x = await book.xray(await _g(disclosed_only), name)
    held = x.get("held") or [-1]
    gaps = (await s.execute(text(IMPACT + " WHERE i.status IN ('open','scenario') AND i.target_id = ANY(CAST(:h AS int[])) ORDER BY abs(coalesce(i.gap, i.expected)) DESC LIMIT 40"),
                            {"h": held})).mappings().all()
    theses = (await s.execute(text("""
        SELECT DISTINCT ON (x.eid, t.id) x.eid, t.id, t.title, t.stance, t.p, t.outcome IS NOT NULL defined
        FROM theses t JOIN pillars p ON p.thesis_id = t.id CROSS JOIN LATERAL unnest(p.entity_ids) x(eid)
        WHERE x.eid = ANY(CAST(:h AS int[])) AND t.superseded_by IS NULL AND t.status IN ('active','needs_review','draft')
          AND """ + VISIBLE_SQL), {"h": held, "uid": uid(), "oid": oid()})).mappings().all()
    by: dict[int, list] = {}
    for r in theses:
        by.setdefault(r["eid"], []).append({"thesis_id": r["id"], "title": r["title"], "stance": r["stance"], "p": r["p"],
                                            "probability_kind": "outcome" if r["defined"] else "assessment"})
    x["positions"] = [{**p, "theses": by.get(p["entity_id"], [])} for p in x.get("positions", [])]
    return {**x, "disclosed_only": disclosed_only, "gaps": [_row(r) for r in gaps]}


@router.get("/book/xray.csv", response_class=PlainTextResponse)
async def xray_csv(name: str = "main", disclosed_only: bool = False):
    import csv
    import io

    x = await book.xray(await _g(disclosed_only), name)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["driver", "ticker", "private", "long", "short", "net", "gross", "verified_share", "cited_share",
                "inferred_share", "position", "side", "weight", "dependency", "via", "quality", "path"])
    for d in x.get("drivers", []):
        for p in d["positions"]:
            w.writerow([d["name"], d["ticker"], d["private"], d["long"], d["short"], d["net"], d["gross"],
                        d["quality"]["verified"], d["quality"]["cited"], d["quality"]["inferred"], p["ticker"], p["side"],
                        p["weight"], p["dependency"], p["via"], p["quality"],
                        " > ".join(f"{h['from']}->{h['to']} ({h.get('disclosure') or 'inferred'})" for h in p["path"])])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"content-disposition": f'attachment; filename="xray-{name}.csv"'})


# ------------------------------------------------------------------ the evidence path
@router.get("/transmission/events/{event_id}/path")
async def event_path(event_id: int):
    from rejo.transmission.path import chain

    out = await chain(event_id)
    if out is None:
        raise HTTPException(404)
    return out


@router.get("/links/{ref}")
async def link_detail(ref: str):
    from rejo.transmission.path import link

    out = await link(ref)
    if out is None:
        raise HTTPException(404)
    return out


@router.get("/pillars/{pid}")
async def pillar_detail(pid: int, s: AsyncSession = Depends(get_session)):
    from rejo.db import Pillar
    from rejo.thesis.access import get_visible

    pl = await s.get(Pillar, pid)
    if pl is None:
        raise HTTPException(404)
    t = await get_visible(s, pl.thesis_id)
    ups = (await s.execute(text("""SELECT u.id, u.direction, u.log_lr, u.p_before, u.p_after, u.rationale, u.source, u.created_at,
            c.id claim_id, c.text, c.quote, c.verdict, c.gate, src.name source_name
        FROM belief_updates u LEFT JOIN claims c ON c.id = u.claim_id LEFT JOIN sources src ON src.id = c.source_id
        WHERE u.pillar_id = :p ORDER BY u.created_at DESC LIMIT 50"""), {"p": pid})).mappings().all()
    from rejo.thesis.access import can_edit

    return {"id": pl.id, "text": pl.text, "p": pl.p, "p_prior": pl.p_prior, "metric_key": pl.metric_key,
            "thesis": {"id": t.id, "title": t.title, "stance": t.stance, "p": t.p, "mine": can_edit(t)},
            "updates": [dict(u) for u in ups]}


@router.post("/links/{ref}/dispute")
async def dispute_link(ref: str, body: dict | None = Body(None)):
    """"This link is wrong": it leaves every path and the X-ray until someone reviews it (review queue)."""
    from rejo.transmission.path import dispute_link as dispute

    if not await dispute(ref, (body or {}).get("note", "")):
        raise HTTPException(400)
    invalidate_graph()
    return {"ok": True}

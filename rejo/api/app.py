"""HTTP API for the web app.

    uv run uvicorn rejo.api.app:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import Claim, Falsifier, FetchRun, Item, ReviewItem, Source, Thesis, ThesisClaim, ThesisEvent, get_session
from rejo.api.lens import Lens, lens_dep, thesis_ids
from rejo.thesis import build as thesis_build

# rejo's own loggers (auth, email) print to stderr next to uvicorn's access log, so failures show in `docker compose logs api`.
_h = logging.StreamHandler()
_h.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
logging.getLogger("rejo").addHandler(_h)
logging.getLogger("rejo").setLevel(logging.INFO)

app = FastAPI(title="rejo", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)

from rejo.api.gate import gate  # noqa: E402
from rejo.auth import can_write, uid  # noqa: E402
from rejo.thesis.access import can_edit, get_editable, get_visible, ours, visible  # noqa: E402
from rejo.config import settings as _settings  # noqa: E402

app.middleware("http")(gate)
# Cross-origin calls: only the marketing site's request-access form (no credentials). The app itself is same-origin.
app.add_middleware(CORSMiddleware, allow_origins=[_settings().site_url, f"https://www.{_settings().domain}",
                                                  "http://localhost:3000", "http://127.0.0.1:3000", "http://127.0.0.1:4000"],
                   allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"], allow_headers=["content-type"], allow_credentials=False)

from rejo.api.routers import (  # noqa: E402
    auto as _auto, beliefs as _beliefs, harness as _harness, inbox as _inbox, docs as _docs, channel as _channel, industry as _industry, supply as _supply, transmission as _transmission, notes as _notes, quant as _quant, universe as _universe, brief as _brief, claims as _claims, desk as _desk, entities as _entities, graph as _graph, grid as _grid, items as _items, ops as _ops,
    prices as _prices, radar as _radar, ripple as _ripple, search as _search, watchlists as _watchlists,
)

for _r in (_radar, _entities, _claims, _search, _graph, _ops, _desk, _items, _prices, _watchlists, _grid, _beliefs, _brief, _ripple, _auto, _quant, _universe, _notes, _channel, _industry, _supply, _transmission, _harness, _inbox, _docs):
    app.include_router(_r.router)
from rejo.auth import routes as _auth_routes  # noqa: E402
from rejo.orgs import routes as _org_routes  # noqa: E402
from rejo.api.routers import hooks as _hooks  # noqa: E402
from rejo.outreach import routes as _outreach  # noqa: E402
from rejo.chain import routes as _chain  # noqa: E402
from rejo.signals import routes as _signals  # noqa: E402

for _r in (_auth_routes, _org_routes, _hooks, _outreach, _chain, _signals):
    app.include_router(_r.router)

JOBS: dict[str, dict] = {}


@app.get("/events/stream")
async def event_stream():
    """Server-sent events: every bus event (item.new, claim.new, thesis.event, source.health), live."""
    import json

    from rejo import events

    async def gen():
        yield "retry: 3000\n\n"
        async for ev in events.subscribe():
            yield f"event: {ev.get('kind', 'message')}\ndata: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/live")
async def live(limit: int = 50, lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    """The most recent items and claims, for the live page's initial render. In a lens: items from sources covering
    its sectors, or whose claims name its companies."""
    stmt = select(Item, Source).join(Source, Source.id == Item.source_id)
    if not lens.all:
        hit = select(Claim.item_id).where(Claim.entity_ids.overlap(lens.ids or [-1]))
        ai = "ai-infrastructure" in lens.industries
        stmt = stmt.where(Source.sector.in_(lens.sector_set) | Item.id.in_(hit) | (Source.themes.any("ai_stack") if ai else False))
    items = (await s.execute(stmt.order_by(Item.fetched_at.desc(), Item.id.desc()).limit(limit))).all()
    return [{"id": i.id, "title": i.title, "url": i.url, "kind": i.kind, "published_at": i.published_at,
             "fetched_at": i.fetched_at, "extract_status": i.extract_status,
             "source": {"id": src.id, "name": src.name, "channel": src.channel, "tier": src.tier}} for i, src in items]


@app.get("/health")
async def health(s: AsyncSession = Depends(get_session)):
    return {"ok": True, "sources": await s.scalar(select(func.count()).select_from(Source))}


# ---------------------------------------------------------------- sources
@app.get("/sources")
async def sources(channel: str | None = None, status: str | None = None, q: str | None = None,
                  limit: int = Query(200, le=2000), offset: int = 0, s: AsyncSession = Depends(get_session)):
    stmt = select(Source)
    if channel:
        stmt = stmt.where(Source.channel == channel)
    if status:
        stmt = stmt.where(Source.resolve_status == status)
    if q:
        stmt = stmt.where(Source.name.ilike(f"%{q}%"))
    total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await s.scalars(stmt.order_by(Source.channel, Source.name).limit(limit).offset(offset))).all()
    last_runs = dict((await s.execute(
        select(FetchRun.source_id, FetchRun.status).distinct(FetchRun.source_id)
        .order_by(FetchRun.source_id, FetchRun.started_at.desc()))).all())
    return {"total": total, "items": [_source(x, last_runs.get(x.id)) for x in rows]}


@app.get("/sources/summary")
async def sources_summary(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(Source.channel, Source.resolve_status, func.count()).group_by(Source.channel, Source.resolve_status))).all()
    by: dict[str, dict[str, int]] = {}
    for ch, st, n in rows:
        by.setdefault(ch, {})[st] = n
    items = dict((await s.execute(select(Item.source_id, func.count()).group_by(Item.source_id))).all())
    chan_items: dict[str, int] = {}
    for sid, ch in (await s.execute(select(Source.id, Source.channel))).all():
        chan_items[ch] = chan_items.get(ch, 0) + items.get(sid, 0)
    return {"channels": [{"channel": ch, "status": st, "items": chan_items.get(ch, 0), "total": sum(st.values())}
                         for ch, st in sorted(by.items(), key=lambda x: -sum(x[1].values()))]}


@app.get("/sources/{source_id:path}")
async def source(source_id: str, s: AsyncSession = Depends(get_session)):
    src = await s.get(Source, source_id)
    if not src:
        raise HTTPException(404)
    runs = (await s.scalars(select(FetchRun).where(FetchRun.source_id == source_id).order_by(FetchRun.started_at.desc()).limit(20))).all()
    items = (await s.scalars(select(Item).where(Item.source_id == source_id).order_by(Item.published_at.desc()).limit(30))).all()
    return {**_source(src, runs[0].status if runs else None), "params": src.params, "extra": src.extra,
            "runs": [{"at": r.started_at, "status": r.status, "items": r.n_items, "new": r.n_new, "ms": r.latency_ms,
                      "error": r.error} for r in runs],
            "items": [{"id": i.id, "title": i.title, "url": i.url, "published_at": i.published_at, "kind": i.kind,
                       "extract_status": i.extract_status} for i in items]}


def _source(x: Source, last_run: str | None) -> dict:
    return {"id": x.id, "name": x.name, "channel": x.channel, "segment": x.segment, "url": x.url, "layers": x.layers,
            "tier": x.tier, "status_sheet": x.status_sheet, "resolve_status": x.resolve_status,
            "access_method": x.access_method, "endpoint": x.endpoint, "auth": x.auth, "resolve_note": x.resolve_note,
            "n_targets": len((x.params or {}).get("targets", [])), "last_fetched_at": x.last_fetched_at, "last_run": last_run}


# ---------------------------------------------------------------- evidence
def _claim(c: Claim, src: Source, it: Item) -> dict:
    return {"id": c.id, "text": c.text, "quote": c.quote, "as_of": c.as_of, "evidence_class": c.evidence_class,
            "entities": c.entities, "metric": c.metric, "value": c.value, "unit": c.unit, "layers": c.layers,
            "score": c.score, "decision": c.decision, "score_parts": c.score_parts,
            "source": {"id": src.id, "name": src.name, "channel": src.channel, "tier": src.tier},
            "item": {"id": it.id, "title": it.title, "url": it.url, "published_at": it.published_at}}


@app.get("/stats")
async def stats(s: AsyncSession = Depends(get_session)):
    async def n(model, *where):
        return await s.scalar(select(func.count()).select_from(model).where(*where))
    return {
        "sources": await n(Source), "fetchable": await n(Source, Source.resolve_status.in_(["resolved", "partial", "fallback", "licensed", "manual"])),
        "items": await n(Item), "items_pending": await n(Item, Item.extract_status == "pending"),
        "claims": await n(Claim), "act": await n(Claim, Claim.decision == "act"),
        "investigate": await n(Claim, Claim.decision == "investigate"),
        "theses": await n(Thesis, Thesis.superseded_by.is_(None)), "open_events": await n(ThesisEvent, ThesisEvent.reviewed.is_(False)),
        "review_open": await n(ReviewItem, ReviewItem.status == "open"),
    }


# ---------------------------------------------------------------- theses
class NewThesis(BaseModel):
    question: str
    as_of: date | None = None
    audit: bool = True
    private: bool = False   # a private draft instead of a thesis shared with the company


@app.post("/theses")
async def create_thesis(body: NewThesis):
    # Repeated clicks on the same question join the build already running instead of paying for another.
    for jid, j in JOBS.items():
        if (j.get("status") == "running" and j.get("question") == body.question and j.get("as_of") == body.as_of
                and j.get("user_id") == uid()):
            return {"job": jid, "joined": True}
    job = uuid.uuid4().hex[:12]
    JOBS[job] = {"status": "running", "question": body.question, "as_of": body.as_of, "user_id": uid()}

    async def go() -> None:
        try:
            t = await thesis_build.build(body.question, as_of=body.as_of, audit=body.audit, user_id=uid(),
                                         private=body.private or not can_write())
            JOBS[job] = {"status": "done", "thesis_id": t.id}
        except Exception as exc:
            JOBS[job] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    asyncio.create_task(go())
    return {"job": job}


@app.get("/jobs/{job}")
async def job_status(job: str):
    if job not in JOBS:
        raise HTTPException(404)
    return JOBS[job]


@app.get("/theses")
async def theses(all_versions: bool = False, lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    stmt = select(Thesis).where(visible())
    if not all_versions:
        stmt = stmt.where(Thesis.superseded_by.is_(None))
    if (ids := await thesis_ids(s, lens)) is not None:
        stmt = stmt.where(Thesis.id.in_(ids or [-1]))
    rows = (await s.scalars(stmt.order_by(Thesis.created_at.desc()))).all()
    from sqlalchemy import text as _text

    ents = {tid: ids or [] for tid, ids in (await s.execute(_text("""
        SELECT thesis_id, array_agg(DISTINCT e) FROM (
          SELECT thesis_id, unnest(entity_ids) e FROM falsifiers UNION ALL SELECT thesis_id, unnest(entity_ids) e FROM pillars) x
        GROUP BY thesis_id"""))).all()}
    open_ev = dict((await s.execute(select(ThesisEvent.thesis_id, func.count()).where(
        ThesisEvent.reviewed.is_(False), ThesisEvent.kind.in_(["kill_risk", "revise", "strengthen"])).group_by(ThesisEvent.thesis_id))).all())
    return [{"id": t.id, "title": t.title, "claim": t.claim, "question": t.question, "stance": t.stance,
             "confidence": t.confidence, "p": t.p, "status": t.status, "version": t.version, "created_at": t.created_at,
             "author": t.author, "as_of": t.as_of, "auto": (t.body or {}).get("auto"), "entity_ids": ents.get(t.id, []),
             "open_events": open_ev.get(t.id, 0), "visibility": t.visibility, "mine": can_edit(t),
             "outcome": t.outcome} for t in rows]


@app.get("/theses/{thesis_id}")
async def thesis(thesis_id: int, s: AsyncSession = Depends(get_session)):
    t = await get_visible(s, thesis_id)
    cl = (await s.execute(select(ThesisClaim, Claim, Source, Item).join(Claim, Claim.id == ThesisClaim.claim_id)
                          .join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
                          .where(ThesisClaim.thesis_id == thesis_id))).all()
    fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == thesis_id))).all()
    evs = (await s.execute(select(ThesisEvent, Claim).join(Claim, Claim.id == ThesisEvent.claim_id, isouter=True)
                           .where(ThesisEvent.thesis_id == thesis_id).order_by(ThesisEvent.created_at.desc()))).all()
    versions = (await s.scalars(select(Thesis).where(Thesis.lineage_id == t.lineage_id, visible()).order_by(Thesis.version))).all()
    # Everything the build searched but did not cite, so "90 claims searched" can be opened, not just counted.
    cited = {c.id for _, c, _, _ in cl}
    rest = [i for i in (t.body or {}).get("evidence_ids") or [] if i not in cited]
    srch = {c.id: (c, src, it) for c, src, it in (await s.execute(
        select(Claim, Source, Item).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
        .where(Claim.id.in_(rest)))).all()} if rest else {}
    from rejo.api.routers.prices import change, history
    from rejo.db import Entity

    ent_ids = sorted({e for _, c, _, _ in cl for e in (c.entity_ids or [])} | {e for f in fals for e in (f.entity_ids or [])})
    tick = (await s.execute(select(Entity.id, Entity.name, Entity.ticker).where(Entity.id.in_(ent_ids), Entity.ticker.is_not(None)))).all() if ent_ids else []
    tickers = []
    for eid, name, tk in tick[:10]:
        pts = await history(tk, "1y")
        tickers.append({"entity_id": eid, "name": name, "ticker": tk, "last": pts[-1]["close"] if pts else None,
                        "since_thesis": change(pts, since=t.created_at.date()), "change_30d": change(pts, 21)})
    from rejo.chain.market import coin_change

    coins = (await s.execute(select(Entity.id, Entity.name, Entity.meta).where(
        Entity.id.in_(ent_ids), Entity.industry == "blockchain", Entity.ticker.is_(None)))).all() if ent_ids else []
    for eid, name, meta in coins[:8]:   # blockchain assets: prices from DefiLlama, not yfinance
        if (meta or {}).get("coin_id"):
            last, since, d30 = await coin_change(meta["coin_id"], t.created_at.date())
            tickers.append({"entity_id": eid, "name": name, "ticker": name, "coin": meta["coin_id"], "last": last,
                            "since_thesis": since, "change_30d": d30})
    return {
        "id": t.id, "title": t.title, "claim": t.claim, "question": t.question, "stance": t.stance,
        "confidence": t.confidence, "p": t.p, "p_prior": t.p_prior, "status": t.status, "version": t.version, "as_of": t.as_of,
        "author": t.author, "auto": (t.body or {}).get("auto"), "provisional": (t.body or {}).get("provisional"),
        "visibility": t.visibility, "mine": can_edit(t), "ours": ours(t), "outcome": t.outcome, "resolution_metric": t.resolution_metric,
        "horizon": t.horizon, "parent_id": (t.body or {}).get("parent_id"), "cause": (t.body or {}).get("cause"),
        "created_at": t.created_at, "superseded_by": t.superseded_by, "body": t.body, "priced_in": t.priced_in,
        "claims": [{**_claim(c, src, it), "role": tc.role, "note": tc.note} for tc, c, src, it in cl],
        "searched": [_claim(*srch[i]) for i in rest if i in srch],
        "falsifiers": [{"id": f.id, "description": f.description, "entities": f.entities, "metric": f.metric,
                        "comparator": f.comparator, "threshold": f.threshold, "effect": f.effect, "status": f.status} for f in fals],
        "events": [{"id": e.id, "kind": e.kind, "match": e.match, "detail": e.detail, "reviewed": e.reviewed,
                    "created_at": e.created_at, "falsifier_id": e.falsifier_id,
                    "claim": {"id": c.id, "text": c.text, "as_of": c.as_of} if c else None} for e, c in evs],
        "versions": [{"id": v.id, "version": v.version, "status": v.status, "created_at": v.created_at} for v in versions],
        "tickers": tickers,
    }


@app.post("/theses/{thesis_id}/revise")
async def revise(thesis_id: int, s: AsyncSession = Depends(get_session)):
    await get_editable(s, thesis_id)
    job = uuid.uuid4().hex[:12]
    JOBS[job] = {"status": "running"}

    async def go() -> None:
        try:
            t = await thesis_build.revise(thesis_id)
            JOBS[job] = {"status": "done", "thesis_id": t.id}
        except Exception as exc:
            JOBS[job] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    asyncio.create_task(go())
    return {"job": job}


class ReviewNote(BaseModel):
    note: str = ""


@app.post("/theses/{thesis_id}/approve")
async def approve_version(thesis_id: int, body: ReviewNote | None = None, s: AsyncSession = Depends(get_session)):
    from rejo.thesis import review

    await get_editable(s, thesis_id)
    return await review.approve(thesis_id, (body or ReviewNote()).note)


@app.post("/theses/{thesis_id}/reject")
async def reject_version(thesis_id: int, body: ReviewNote | None = None, s: AsyncSession = Depends(get_session)):
    from rejo.thesis import review

    await get_editable(s, thesis_id)
    return await review.reject(thesis_id, (body or ReviewNote()).note)


@app.post("/theses/{thesis_id}/fork")
async def fork_thesis(thesis_id: int, to: str = "org", s: AsyncSession = Depends(get_session)):
    """Copy a house thesis into your company (to=org, editors) or into your private drafts (to=private)."""
    from rejo.thesis import review

    await get_visible(s, thesis_id)
    if to == "org" and not can_write():
        raise HTTPException(403, "viewers can copy into their private drafts only")
    return await review.fork(thesis_id, to="private" if to == "private" else "org")


@app.get("/theses/{thesis_id}/diff")
async def thesis_diff(thesis_id: int, against: int | None = None, s: AsyncSession = Depends(get_session)):
    from rejo.thesis import diff, review

    await get_visible(s, thesis_id)
    if against is not None:
        await get_visible(s, against)
    return {**await diff.diff(thesis_id, against), "reviews": await review.history(thesis_id)}


@app.get("/theses/{thesis_id}/confidence")
async def thesis_confidence(thesis_id: int, s: AsyncSession = Depends(get_session)):
    from rejo.thesis.confidence import evidence_confidence

    t = await get_visible(s, thesis_id)
    return {**await evidence_confidence(thesis_id), "probability": t.p, "outcome": t.outcome,
            "probability_kind": "outcome" if t.outcome else "assessment"}


@app.post("/beliefs/updates/{update_id}/dispute")
async def dispute_update(update_id: int, body: ReviewNote | None = None):
    from rejo.thesis import review

    return await review.dispute(update_id, (body or ReviewNote()).note)


class ImportIn(BaseModel):
    text: str | None = None
    filename: str | None = None
    content_base64: str | None = None


@app.post("/theses/import")
async def import_thesis(body: ImportIn):
    """Paste a thesis or send a PDF / DOCX / Markdown / text file (base64). Returns a job; the result is a private draft."""
    from rejo.thesis import importer

    if body.content_base64:
        doc = importer.text_of(body.filename, importer.decode(body.content_base64))
    elif body.text and len(body.text.strip()) >= 80:
        doc = body.text.strip()[: importer.MAX_CHARS]
    else:
        raise HTTPException(400, "send text (80+ characters) or a file")
    job = uuid.uuid4().hex[:12]
    JOBS[job] = {"status": "running", "user_id": uid()}
    user = uid()

    async def go() -> None:
        try:
            t = await importer.import_thesis(doc, user_id=user, filename=body.filename)
            JOBS[job] = {"status": "done", "thesis_id": t.id}
        except Exception as exc:
            JOBS[job] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    asyncio.create_task(go())
    return {"job": job}


@app.get("/theses/{thesis_id}/export.json")
async def export_thesis(thesis_id: int, s: AsyncSession = Depends(get_session)):
    from fastapi.responses import JSONResponse

    from rejo.thesis.export import record

    await get_visible(s, thesis_id)
    return JSONResponse(await record(thesis_id),
                        headers={"content-disposition": f'attachment; filename="rejo-thesis-{thesis_id}.json"'})


class EventReview(BaseModel):
    action: str = "accept"     # accept: the kill fact stands | dismiss: it does not apply (its probability move is undone)
    note: str = ""


@app.post("/events/{event_id}/review")
async def review_event(event_id: int, body: EventReview | None = None, s: AsyncSession = Depends(get_session)):
    from rejo.thesis import review

    e = await s.get(ThesisEvent, event_id)
    if not e:
        raise HTTPException(404)
    await get_editable(s, e.thesis_id)
    body = body or EventReview()
    if body.action not in ("accept", "dismiss"):
        raise HTTPException(400, "action must be accept|dismiss")
    return await review.event(event_id, body.action, body.note)


@app.get("/review")
async def review(s: AsyncSession = Depends(get_session)):
    rows = (await s.scalars(select(ReviewItem).where(ReviewItem.status == "open").order_by(ReviewItem.created_at.desc()).limit(200))).all()
    return [{"id": r.id, "kind": r.kind, "ref": r.ref, "payload": r.payload, "created_at": r.created_at} for r in rows]


@app.post("/review/{rid}/{action}")
async def review_action(rid: int, action: str, s: AsyncSession = Depends(get_session)):
    r = await s.get(ReviewItem, rid)
    if not r or action not in ("accept", "reject"):
        raise HTTPException(400)
    r.status = "accepted" if action == "accept" else "rejected"
    if r.kind == "link" and action == "reject":  # the dispute is rejected: the link is restored
        from sqlalchemy import text as _t

        if r.ref.startswith("s"):
            await s.execute(_t("""UPDATE supply_relations SET status = CASE WHEN evidence @> '[{"verified": true}]' THEN 'verified'
                WHEN evidence @> '[{"cited": true}]' THEN 'cited' ELSE 'unverified' END WHERE id = :i"""), {"i": int(r.ref[1:])})
        else:
            a, b = (int(x) for x in r.ref[1:].split("-", 1))
            await s.execute(_t("UPDATE entity_links SET disputed = false WHERE (src = :a AND dst = :b) OR (src = :b AND dst = :a)"),
                            {"a": a, "b": b})
        from rejo.api.routers.transmission import invalidate_graph

        invalidate_graph()
    if r.kind == "entity_merge" and action == "accept":
        from rejo.db import EntityAlias
        new_id, old_id = (int(x) for x in r.ref.split("->"))
        await s.execute(EntityAlias.__table__.update().where(EntityAlias.entity_id == new_id).values(entity_id=old_id, rule="review_merge"))
        await s.execute(Claim.__table__.update().where(Claim.entity_ids.any(new_id))
                        .values(entity_ids=func.array_replace(Claim.entity_ids, new_id, old_id)))
    await s.commit()
    return {"ok": True}

"""A thesis as a graph: thesis -> mechanism steps -> claims -> entities / sources, falsifiers -> entities."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import get_visible
from rejo.db import Claim, Entity, Falsifier, Source, Thesis, ThesisClaim, ThesisEvent, get_session

router = APIRouter()


@router.get("/theses/{tid}/graph")
async def thesis_graph(tid: int, s: AsyncSession = Depends(get_session)):
    t = await get_visible(s, tid)
    if not t:
        raise HTTPException(404)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid, kind, label, **kw):
        nodes.setdefault(nid, {"id": nid, "kind": kind, "label": label, **kw})

    def edge(a, b, kind, **kw):
        edges.append({"id": f"{a}->{b}:{kind}", "source": a, "target": b, "kind": kind, **kw})

    node(f"t{t.id}", "thesis", t.title or t.question, status=t.status)
    rows = (await s.execute(select(ThesisClaim, Claim, Source).join(Claim, Claim.id == ThesisClaim.claim_id)
                            .join(Source, Source.id == Claim.source_id).where(ThesisClaim.thesis_id == tid))).all()
    ent_ids: set[int] = set()
    for tc, c, src in rows:
        node(f"c{c.id}", "claim", c.text[:90], role=tc.role, score=c.score, decision=c.decision, ref=c.id)
        node(f"s{src.id}", "source", src.name, tier=src.tier or "U", channel=src.channel, ref=src.id)
        edge(f"s{src.id}", f"c{c.id}", "reports")
        ent_ids |= set(c.entity_ids or [])
    draft = (t.body or {}).get("draft") or {}
    for i, step in enumerate(draft.get("mechanism", [])):
        sid = f"m{i}"
        node(sid, "step", f"{i + 1}. {step['text'][:80]}", text=step["text"])
        edge(f"t{t.id}", sid, "because")
        for cid in step.get("claim_ids", []):
            if f"c{cid}" in nodes:
                edge(f"c{cid}", sid, "supports")
    for tc, c, _ in rows:
        if not any(e["target"].startswith("m") and e["source"] == f"c{c.id}" for e in edges):
            edge(f"c{c.id}", f"t{t.id}", "supports" if tc.role == "support" else "counters")
    fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == tid))).all()
    for f in fals:
        node(f"f{f.id}", "falsifier", f.description[:90], effect=f.effect, status=f.status, ref=f.id)
        edge(f"f{f.id}", f"t{t.id}", "threatens" if f.effect != "strengthen" else "would_confirm")
        ent_ids |= set(f.entity_ids or [])
    ents = {e.id: e for e in (await s.scalars(select(Entity).where(Entity.id.in_(ent_ids)))).all()} if ent_ids else {}
    for tc, c, _ in rows:
        for eid in c.entity_ids or []:
            if eid in ents:
                node(f"e{eid}", "entity", ents[eid].name, entity_kind=ents[eid].kind, ref=eid)
                edge(f"c{c.id}", f"e{eid}", "about")
    for f in fals:
        for eid in f.entity_ids or []:
            if eid in ents:
                node(f"e{eid}", "entity", ents[eid].name, entity_kind=ents[eid].kind, ref=eid)
                edge(f"f{f.id}", f"e{eid}", "watches")
    for ev in (await s.scalars(select(ThesisEvent).where(ThesisEvent.thesis_id == tid, ThesisEvent.claim_id.is_not(None),
                                                         ThesisEvent.falsifier_id.is_not(None)))).all():
        c = await s.get(Claim, ev.claim_id)
        node(f"c{c.id}", "claim", c.text[:90], role="event", score=c.score, decision=c.decision, ref=c.id)
        edge(f"c{c.id}", f"f{ev.falsifier_id}", "triggers", effect=ev.kind, reviewed=ev.reviewed)
    return {"nodes": list(nodes.values()), "edges": edges}

"""Evidence harness: a claim's verification (verdict, passages, trace), admin status, and the hand-labelled eval set."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth.routes import admin_only
from rejo.db import Claim, EvidenceLink, Item, Job, Label, Source, User, Verification, get_session

router = APIRouter(tags=["harness"])


@router.get("/claims/{cid}/verification")
async def verification(cid: int, s: AsyncSession = Depends(get_session)):
    """The latest verification of a claim and its history: why it is (or is not) allowed to move a thesis."""
    c = await s.get(Claim, cid)
    if c is None:
        raise HTTPException(404)
    vs = (await s.scalars(select(Verification).where(Verification.claim_id == cid).order_by(Verification.id.desc()))).all()
    out = {"claim_id": cid, "gate": c.gate, "verdict": c.verdict, "speaker": c.speaker, "start_s": c.start_s,
           "end_s": c.end_s, "claim_type": c.claim_type, "latest": None, "history": []}
    if not vs:
        q = await s.scalar(select(Job.status).where(Job.kind == "verify_claim", Job.payload["claim_id"].as_integer() == cid))
        out["queued"] = q
        return out
    v = vs[0]
    ev = (await s.scalars(select(EvidenceLink).where(EvidenceLink.verification_id == v.id).order_by(EvidenceLink.id))).all()
    out["latest"] = {
        "id": v.id, "verdict": v.verdict, "claim_type": v.claim_type, "scope": v.scope, "atoms": v.atoms,
        "rationale": v.rationale, "uncertainty": v.uncertainty, "open_question": v.open_question,
        "review_at": v.review_at, "resolves_at": v.resolves_at, "model": v.model, "policy_version": v.policy_version,
        "trace": v.search_trace, "reused_ids": v.reused_ids, "usd": v.usd, "pages_read": v.pages_read,
        "tool_calls": v.tool_calls, "duration_ms": v.duration_ms, "created_at": v.created_at,
        "evidence": [{"relation": e.relation, "grade": e.grade, "quote": e.exact_quote, "url": e.url,
                      "source_kind": e.source_kind, "origin": e.origin_key, "locator": e.locator,
                      "published_at": e.published_at, "evidence_claim_id": e.evidence_claim_id} for e in ev]}
    out["history"] = [{"id": x.id, "verdict": x.verdict, "created_at": x.created_at, "policy_version": x.policy_version}
                      for x in vs[1:]]
    return out


# ------------------------------------------------------------------ admin
@router.get("/admin/harness")
async def status(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    from rejo.config import settings
    from rejo.harness import jobs
    from rejo.llm import spent_today

    verdicts = dict((await s.execute(select(Verification.verdict, func.count()).where(
        Verification.superseded_by.is_(None)).group_by(Verification.verdict))).all())
    gates = dict((await s.execute(select(Claim.gate, func.count()).where(Claim.gate.is_not(None)).group_by(Claim.gate))).all())
    dead = (await s.scalars(select(Job).where(Job.status == "dead").order_by(Job.id.desc()).limit(20))).all()
    return {"gate_live": settings().verify_gate, "budget_usd": settings().verify_daily_budget_usd,
            "spent_today": round(await spent_today("verify"), 4), "jobs": await jobs.stats(), "verdicts": verdicts,
            "gates": gates, "dead": [{"id": j.id, "kind": j.kind, "payload": j.payload, "error": j.error} for j in dead]}


@router.post("/admin/harness/verify/{cid}")
async def verify_now(cid: int, _: User = Depends(admin_only)):
    from rejo.harness import jobs
    from rejo.harness.verify import POLICY_VERSION

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    jid = await jobs.enqueue("verify_claim", f"verify:{cid}:{POLICY_VERSION}:manual:{stamp}", {"claim_id": cid}, priority=50)
    return {"job_id": jid}


# ------------------------------------------------------------------ labels (the eval yardstick)
CATEGORIES = {
    # category: (how many, SQL condition over c=claims, s=sources, i=items)
    "financial": (20, "c.metric_key IS NOT NULL AND c.value IS NOT NULL AND s.channel NOT IN ('X','Reddit')"),
    "supply": (20, r"c.text ~* '(supplier|supplies|supplied|customer|orders? from|sources? from|buys? from|purchases? from|contract with)'"),
    "identity_date": (15, r"(cardinality(c.entity_ids) < cardinality(c.entities) OR c.text ~* '\m(Q[1-4]|FY ?\d{2,4}|fiscal|quarter)\M')"),
    "forecast": (15, r"c.text ~* '\m(will|expects?|expected|guidance|forecasts?|plans? to|targets?|outlook)\M'"),
    "wrong_number": (15, "c.status IN ('unverified', 'contradicted')"),
    "transcript": (15, "(i.kind IN ('episode','video','transcript') OR s.channel IN ('YouTube','Podcasts'))"),
}
NOT_PRIMARY = ("s.channel NOT IN ('Filings & IR','Government & market data','Prediction markets') "
               "AND i.kind NOT IN ('filing','regulation','market') AND c.source_id NOT IN ('rejo:sec-xbrl','rejo:market-data')")


@router.post("/admin/labels/sample")
async def sample(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Draw the stratified eval set (100 real, non-primary claims). Re-running only tops up missing categories."""
    await s.execute(text("SELECT setseed(0.42)"))
    added = {}
    for cat, (n, cond) in CATEGORIES.items():
        have = await s.scalar(select(func.count()).select_from(Label).where(Label.category == cat))
        want = n - (have or 0)
        if want <= 0:
            continue
        ids = (await s.execute(text(
            f"SELECT c.id FROM claims c JOIN sources s ON s.id = c.source_id JOIN items i ON i.id = c.item_id "
            f"WHERE {NOT_PRIMARY} AND {cond} AND c.superseded_by IS NULL AND length(c.text) > 30 "
            f"AND NOT EXISTS (SELECT 1 FROM labels l WHERE l.claim_id = c.id) ORDER BY random() LIMIT :n"), {"n": want})).scalars().all()
        for cid in ids:
            s.add(Label(claim_id=cid, category=cat))
        added[cat] = len(ids)
    await s.commit()
    return {"added": added}


@router.post("/admin/labels/sample-links")
async def sample_links(n: int = 50, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Draw supply links to label (does the cited source really state this relationship?), spread across disclosure
    types and statuses so precision can be read per type."""
    await s.execute(text("SELECT setseed(0.17)"))
    ids = (await s.execute(text("""
        SELECT id FROM (SELECT r.id, row_number() OVER (PARTITION BY r.disclosure, r.status ORDER BY random()) k
                        FROM supply_relations r WHERE r.status IN ('verified','cited')
                          AND NOT EXISTS (SELECT 1 FROM labels l WHERE l.link_id = r.id)) x
        ORDER BY k, random() LIMIT :n"""), {"n": n})).scalars().all()
    for rid in ids:
        s.add(Label(target="link", link_id=rid, category="link"))
    await s.commit()
    return {"added": {"link": len(ids)}}


@router.get("/admin/labels")
async def labels(state: Literal["todo", "done", "all"] = "todo", _: User = Depends(admin_only),
                 s: AsyncSession = Depends(get_session)):
    """The claims to label, with their own source, and never the harness's verdict: labels must be independent."""
    q = (select(Label, Claim, Source, Item).join(Claim, Claim.id == Label.claim_id).join(Source, Source.id == Claim.source_id)
         .join(Item, Item.id == Claim.item_id).order_by(Label.category, Label.id))
    if state == "todo":
        q = q.where(Label.verdict.is_(None))
    elif state == "done":
        q = q.where(Label.verdict.is_not(None))
    rows = (await s.execute(q)).all()
    lq = text("""SELECT l.id, l.verdict, l.passage_url, l.passage, l.scope_note, r.id rid, r.relation, r.what, r.evidence,
                        b.name buyer, sp.name supplier
                 FROM labels l JOIN supply_relations r ON r.id = l.link_id JOIN entities b ON b.id = r.buyer_id
                 JOIN entities sp ON sp.id = r.supplier_id
                 WHERE l.target = 'link' AND (:st = 'all' OR (:st = 'todo') = (l.verdict IS NULL)) ORDER BY l.id""")
    links = (await s.execute(lq, {"st": state})).mappings().all()
    total = await s.scalar(select(func.count()).select_from(Label))
    done = await s.scalar(select(func.count()).select_from(Label).where(Label.verdict.is_not(None)))
    return {"total": total, "done": done, "labels": [{
        "id": lb.id, "target": "claim", "category": lb.category, "verdict": lb.verdict, "passage_url": lb.passage_url,
        "passage": lb.passage, "scope_note": lb.scope_note, "claim_id": c.id, "text": c.text, "quote": c.quote, "as_of": c.as_of,
        "entities": c.entities, "source": src.name, "channel": src.channel, "url": it.url, "title": it.title,
        "published_at": it.published_at} for lb, c, src, it in rows] + [{
        "id": r["id"], "target": "link", "category": "link", "verdict": r["verdict"], "passage_url": r["passage_url"],
        "passage": r["passage"], "scope_note": r["scope_note"], "link_id": r["rid"],
        "text": f"{r['supplier']} supplies {r['buyer']}" + (f" ({r['what']})" if r["what"] else ""),
        "quote": ((r["evidence"] or [{}])[0] or {}).get("quote", ""), "source": "supply research", "channel": "receipts",
        "url": ((r["evidence"] or [{}])[0] or {}).get("url", ""), "title": f"{len(r['evidence'] or [])} receipt(s)",
        "as_of": None} for r in links]}


class LabelIn(BaseModel):
    verdict: Literal["SUPPORTED", "CONTRADICTED", "MIXED", "INSUFFICIENT", "ATTRIBUTED_ONLY"] | None
    passage_url: str | None = None
    passage: str | None = None
    scope_note: str | None = None


@router.put("/admin/labels/{lid}")
async def put_label(lid: int, body: LabelIn, u: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    lb = await s.get(Label, lid)
    if lb is None:
        raise HTTPException(404)
    lb.verdict, lb.passage_url, lb.passage, lb.scope_note = body.verdict, body.passage_url, body.passage, body.scope_note
    lb.labeled_by, lb.labeled_at = (u.id if u else None), datetime.now(timezone.utc)
    await s.commit()
    return {"ok": True}

"""The IC memo as a structured report (rendered as the printable PDF page) with an audit appendix: who exported it
and when, for which company, the version and approval history, how the evidence was checked, and a fingerprint of the
portable evidence record (rejo/thesis/export.py) so the PDF can be matched to the JSON it summarises.

Every export is written to the thesis's review log (target "export")."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from rejo.auth import person
from rejo.config import settings
from rejo.db import Claim, Falsifier, Item, Org, Source, Thesis, ThesisClaim, ThesisReview, User, Verification, session


def fingerprint(record: dict) -> str:
    """SHA-256 of the evidence record without its export timestamp and export log: the same evidence gives the same
    fingerprint, however often it is exported."""
    body = {k: v for k, v in record.items() if k != "exported_at"}
    # Exporting is logged in the review history; those rows must not change the fingerprint of the evidence itself.
    body["reviews"] = [r for r in body.get("reviews", []) if r.get("target") != "export"]
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


async def report(tid: int) -> dict:
    from rejo.beliefs.ledger import drift, timeline
    from rejo.harness.verify import POLICY_VERSION
    from rejo.thesis.confidence import evidence_confidence
    from rejo.thesis.export import record
    from rejo.thesis.review import history

    tl = await timeline(tid)
    flags = await drift(tid)
    async with session() as s:
        t = await s.get(Thesis, tid)
        rows = (await s.execute(select(ThesisClaim, Claim, Source, Item).join(Claim, Claim.id == ThesisClaim.claim_id)
                                .join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
                                .where(ThesisClaim.thesis_id == tid))).all()
        fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == tid))).all()
        vers = {v.claim_id: v for v in (await s.scalars(select(Verification).where(
            Verification.claim_id.in_([c.id for _, c, _, _ in rows] or [-1]), Verification.superseded_by.is_(None)))).all()}
        versions = (await s.scalars(select(Thesis).where(Thesis.lineage_id == t.lineage_id).order_by(Thesis.version))).all()
        org = await s.get(Org, t.org_id) if t.org_id else None
        me = await s.get(User, person()) if person() else None
        people = {u.id: u for u in (await s.scalars(select(User))).all()}
    d = (t.body or {}).get("draft") or {}

    # Receipts are numbered in the order they are first cited, so [1] in the text is row 1 in the table.
    order: list[int] = []
    for part in (d.get("mechanism", []), d.get("risks", [])):
        for m in part:
            for i in m.get("claim_ids", []):
                if i not in order:
                    order.append(i)
    by_id = {c.id: (tc, c, src, it) for tc, c, src, it in rows}
    order += [i for i in sorted(by_id, key=lambda i: (by_id[i][0].role != "support", i)) if i not in order]
    num = {cid: n + 1 for n, cid in enumerate(order)}
    receipts = []
    for cid in order:
        if cid not in by_id:
            continue
        tc, c, src, it = by_id[cid]
        v = vers.get(cid)
        receipts.append({"n": num[cid], "claim_id": cid, "role": tc.role, "text": c.text, "quote": c.quote, "source": src.name,
                         "tier": src.tier, "as_of": c.as_of, "url": it.url, "check": c.gate or c.status,
                         "verdict": v.verdict if v else None})

    def cite(items):
        return [{"text": m.get("text", ""), "refs": [num[i] for i in m.get("claim_ids", []) if i in num]} for m in items]

    rec = await record(tid)
    conf = await evidence_confidence(tid)
    now = datetime.now(timezone.utc)
    verdicts = Counter(r["verdict"] or "not checked" for r in receipts)
    gates = Counter(r["check"] or "unchecked" for r in receipts)
    name = lambda uid_: (people[uid_].name or people[uid_].email) if uid_ in people else ("rejo" if not uid_ else f"user {uid_}")
    reviews = [{**r, "who": name(r["user_id"])} for r in await history(tid)]
    out = {
        "thesis": {"id": t.id, "title": t.title, "claim": t.claim, "question": t.question, "stance": t.stance,
                   "status": t.status, "version": t.version, "lineage_id": t.lineage_id, "created_at": t.created_at,
                   "horizon": t.horizon, "outcome": t.outcome, "p": t.p, "p_prior": t.p_prior,
                   "probability_kind": "outcome" if t.outcome else "assessment", "visibility": t.visibility,
                   "author": t.author},
        "pillars": [{"text": p["text"], "p": p["p"], "p_prior": p["p_prior"]} for p in tl["pillars"]],
        "mechanism": cite(d.get("mechanism", [])), "risks": cite(d.get("risks", [])), "gaps": d.get("gaps", []),
        "kill_facts": [{"description": f.description, "effect": f.effect, "status": f.status,
                        "test": f"{f.metric} {f.comparator or ''} {f.threshold if f.threshold is not None else ''}".strip() if f.metric else None}
                       for f in fals],
        "priced_in": (t.priced_in or {}).get("model_view"), "flags": flags, "confidence": conf, "receipts": receipts,
        "audit": {
            "exported_at": now, "exported_by": (me.name or me.email) if me else "Owner (local)",
            "exported_by_email": me.email if me else None, "company": org.name if org else ("rejo (house)" if t.visibility == "house" else None),
            "fingerprint": fingerprint(rec), "record_format": rec["format"],
            "versions": [{"version": v.version, "id": v.id, "status": v.status, "created_at": v.created_at,
                          "published_by": name((v.body or {}).get("published_by")) if (v.body or {}).get("published_by") else None}
                         for v in versions],
            "reviews": reviews[:40],
            "evidence": {"cited": len(receipts), "verdicts": dict(verdicts), "gates": dict(gates),
                         "check_policy": POLICY_VERSION, "gate_live": settings().verify_gate},
            "belief_updates": len(rec["belief_updates"]),
            "model_audit": ((t.body or {}).get("audit") or {}).get("verdict"),
            "models": {"drafting": settings().model_reason, "audit": settings().model_audit, "extraction": settings().model_bulk},
        },
    }
    async with session() as s:   # one log row per person per thesis per 10 minutes (reloads are not new exports)
        recent = await s.scalar(select(ThesisReview.id).where(
            ThesisReview.thesis_id == t.id, ThesisReview.user_id == person(), ThesisReview.target == "export",
            ThesisReview.created_at > now - timedelta(minutes=10)).limit(1))
        if recent is None:
            s.add(ThesisReview(thesis_id=t.id, user_id=person(), target="export", target_id=t.id, action="export",
                               note=f"IC memo exported for {org.name if org else 'rejo'} · fingerprint {out['audit']['fingerprint'][:16]}"))
            await s.commit()
    return out

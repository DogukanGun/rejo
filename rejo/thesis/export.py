"""The portable evidence record of a thesis (format: docs/export-format.md). Everything needed to re-check it outside
rejo: every version, its pillars, kill facts and outcome; every cited claim with its verbatim quote, source URL and
original-source verification (passages included); every belief move; every analyst review."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from rejo.db import (BeliefUpdate, Claim, EvidenceLink, Falsifier, Item, Pillar, Source, Thesis, ThesisClaim, ThesisEvent,
                     Verification, session)

FORMAT = "rejo.thesis-record/1"


def _iso(x):
    return x.isoformat() if hasattr(x, "isoformat") else x


async def record(tid: int) -> dict:
    from rejo.thesis.confidence import evidence_confidence
    from rejo.thesis.review import history

    async with session() as s:
        t = await s.get(Thesis, tid)
        versions = (await s.scalars(select(Thesis).where(Thesis.lineage_id == t.lineage_id).order_by(Thesis.version))).all()
        out_versions, claim_ids = [], set()
        for v in versions:
            pls = (await s.scalars(select(Pillar).where(Pillar.thesis_id == v.id).order_by(Pillar.idx))).all()
            fs = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == v.id))).all()
            tcs = (await s.scalars(select(ThesisClaim).where(ThesisClaim.thesis_id == v.id))).all()
            evs = (await s.scalars(select(ThesisEvent).where(ThesisEvent.thesis_id == v.id).order_by(ThesisEvent.created_at))).all()
            claim_ids |= {x.claim_id for x in tcs}
            out_versions.append({
                "id": v.id, "version": v.version, "status": v.status, "created_at": _iso(v.created_at), "title": v.title,
                "claim": v.claim, "stance": v.stance, "outcome": v.outcome, "resolution_metric": v.resolution_metric,
                "horizon": _iso(v.horizon), "probability": v.p, "probability_at_start": v.p_prior,
                "probability_kind": "outcome" if v.outcome else "assessment", "model_confidence": v.confidence,
                "cause": (v.body or {}).get("cause"), "parent_id": (v.body or {}).get("parent_id"),
                "audit": (v.body or {}).get("audit"), "gaps": ((v.body or {}).get("draft") or {}).get("gaps"),
                "pillars": [{"id": p.id, "text": p.text, "p_prior": p.p_prior, "p": p.p, "metric": p.metric_key} for p in pls],
                "kill_facts": [{"id": f.id, "description": f.description, "metric": f.metric, "comparator": f.comparator,
                                "threshold": f.threshold, "effect": f.effect, "status": f.status} for f in fs],
                "evidence": [{"claim_id": x.claim_id, "role": x.role, "note": x.note} for x in tcs],
                "events": [{"id": e.id, "kind": e.kind, "match": e.match, "detail": e.detail, "claim_id": e.claim_id,
                            "reviewed": e.reviewed, "created_at": _iso(e.created_at)} for e in evs]})
        ups = (await s.scalars(select(BeliefUpdate).where(BeliefUpdate.thesis_id.in_([v.id for v in versions]))
                               .order_by(BeliefUpdate.created_at))).all()
        claim_ids |= {u.claim_id for u in ups if u.claim_id}
        rows = (await s.execute(select(Claim, Source, Item).join(Source, Source.id == Claim.source_id)
                                .join(Item, Item.id == Claim.item_id).where(Claim.id.in_(claim_ids or {-1})))).all()
        vers = {v.claim_id: v for v in (await s.scalars(select(Verification).where(
            Verification.claim_id.in_(claim_ids or {-1}), Verification.superseded_by.is_(None)))).all()}
        links = (await s.scalars(select(EvidenceLink).where(EvidenceLink.verification_id.in_([v.id for v in vers.values()] or [-1])))).all()
    by_ver: dict[int, list] = {}
    for e in links:
        by_ver.setdefault(e.verification_id, []).append({"relation": e.relation, "grade": e.grade, "quote": e.exact_quote,
                                                         "url": e.url, "source_kind": e.source_kind, "origin": e.origin_key,
                                                         "locator": e.locator, "published_at": _iso(e.published_at)})
    claims = []
    for c, src, it in rows:
        v = vers.get(c.id)
        claims.append({"id": c.id, "text": c.text, "quote": c.quote, "as_of": _iso(c.as_of), "metric": c.metric_key,
                       "value": c.value, "unit": c.unit, "evidence_class": c.evidence_class, "status": c.status,
                       "speaker": c.speaker, "start_s": c.start_s, "end_s": c.end_s,
                       "source": {"id": src.id, "name": src.name, "channel": src.channel, "tier": src.tier},
                       "document": {"url": it.url, "title": it.title, "published_at": _iso(it.published_at), "kind": it.kind},
                       "verification": None if v is None else {
                           "verdict": v.verdict, "rationale": v.rationale, "open_question": v.open_question,
                           "policy_version": v.policy_version, "model": v.model, "checked_at": _iso(v.created_at),
                           "passages": by_ver.get(v.id, [])}})
    return {"format": FORMAT, "exported_at": datetime.now(timezone.utc).isoformat(), "thesis_id": tid,
            "lineage_id": t.lineage_id, "evidence_confidence": await evidence_confidence(tid), "versions": out_versions,
            "belief_updates": [{"id": u.id, "thesis_id": u.thesis_id, "pillar_id": u.pillar_id, "claim_id": u.claim_id,
                                "log_lr": u.log_lr, "p_before": u.p_before, "p_after": u.p_after,
                                "thesis_p_before": u.thesis_p_before, "thesis_p_after": u.thesis_p_after,
                                "rationale": u.rationale, "source": u.source, "created_at": _iso(u.created_at)} for u in ups],
            "reviews": [{k: _iso(v) for k, v in r.items()} for r in await history(tid)],
            "claims": sorted(claims, key=lambda c: c["id"])}

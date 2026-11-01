"""Before/after between two versions of a thesis: what changed, what caused it, and the counter-evidence that is new."""

from __future__ import annotations

from sqlalchemy import select

from rejo.db import BeliefUpdate, Claim, Falsifier, Pillar, Source, Thesis, ThesisClaim, ThesisEvent, session
from rejo.evidence.score import similarity

MATCH = 0.5


def _pair(old: list, new: list, text) -> tuple[list, list, list]:
    """Match items across versions by text similarity: (changed/kept pairs, removed, added)."""
    left, pairs = list(old), []
    added = []
    for n in new:
        best = max(left, key=lambda o: similarity(text(o), text(n)), default=None)
        if best is not None and similarity(text(best), text(n)) >= MATCH:
            pairs.append((best, n))
            left.remove(best)
        else:
            added.append(n)
    return pairs, left, added


async def _claims(s, tid: int) -> dict[int, dict]:
    rows = (await s.execute(select(ThesisClaim.role, ThesisClaim.note, Claim.id, Claim.text, Source.name)
                            .join(Claim, Claim.id == ThesisClaim.claim_id).join(Source, Source.id == Claim.source_id)
                            .where(ThesisClaim.thesis_id == tid))).all()
    return {cid: {"id": cid, "role": role, "note": note, "text": text, "source": src} for role, note, cid, text, src in rows}


async def diff(tid: int, against: int | None = None) -> dict:
    async with session() as s:
        new = await s.get(Thesis, tid)
        if new is None:
            return {}
        if against is None:
            against = (new.body or {}).get("parent_id") or await s.scalar(
                select(Thesis.id).where(Thesis.lineage_id == new.lineage_id, Thesis.version == new.version - 1))
        old = await s.get(Thesis, against) if against else None
        if old is None:
            return {"thesis_id": tid, "against": None, "first_version": True}
        fields = {}
        for f in ("title", "claim", "stance", "p", "confidence", "outcome", "horizon", "status"):
            a, b = getattr(old, f), getattr(new, f)
            if a != b:
                fields[f] = {"before": a, "after": b}
        pls = lambda t_: s.scalars(select(Pillar).where(Pillar.thesis_id == t_).order_by(Pillar.idx))
        pairs, removed, added = _pair((await pls(old.id)).all(), (await pls(new.id)).all(), lambda p: p.text)
        pillars = {"changed": [{"before": o.text, "after": n.text, "p_before": o.p, "p_after": n.p} for o, n in pairs
                               if o.text != n.text or abs((o.p or 0) - (n.p or 0)) >= 0.005],
                   "removed": [{"text": o.text, "p": o.p} for o in removed], "added": [{"text": n.text, "p": n.p} for n in added]}
        fs = lambda t_: s.scalars(select(Falsifier).where(Falsifier.thesis_id == t_))
        _, f_rem, f_add = _pair((await fs(old.id)).all(), (await fs(new.id)).all(), lambda f: f.description)
        falsifiers = {"removed": [{"description": f.description, "effect": f.effect} for f in f_rem],
                      "added": [{"description": f.description, "effect": f.effect} for f in f_add]}
        co, cn = await _claims(s, old.id), await _claims(s, new.id)
        claims = {role: {"added": [cn[i] for i in cn if cn[i]["role"] == role and (i not in co or co[i]["role"] != role)],
                         "removed": [co[i] for i in co if co[i]["role"] == role and (i not in cn or cn[i]["role"] != role)]}
                  for role in ("support", "counter")}
        cause = (new.body or {}).get("cause") or {}
        evs = (await s.execute(select(ThesisEvent, Claim).join(Claim, Claim.id == ThesisEvent.claim_id, isouter=True)
                               .where(ThesisEvent.id.in_(cause.get("event_ids") or [-1])))).all()
        ups = (await s.execute(select(BeliefUpdate, Claim).join(Claim, Claim.id == BeliefUpdate.claim_id, isouter=True)
                               .where(BeliefUpdate.id.in_(cause.get("belief_update_ids") or [-1]))
                               .order_by(BeliefUpdate.created_at))).all()
        causes = ([{"kind": "event", "id": e.id, "effect": e.kind, "detail": e.detail, "claim_id": c.id if c else None,
                    "claim": c.text if c else None, "created_at": e.created_at} for e, c in evs]
                  + [{"kind": "belief_update", "id": u.id, "delta": round((u.thesis_p_after or 0) - (u.thesis_p_before or 0), 4),
                      "rationale": u.rationale, "claim_id": c.id if c else None, "claim": c.text if c else None,
                      "source": u.source, "created_at": u.created_at} for u, c in ups])
    return {"thesis_id": tid, "against": old.id, "version_before": old.version, "version_after": new.version,
            "fields": fields, "pillars": pillars, "falsifiers": falsifiers, "claims": claims, "causes": causes,
            "new_counter_evidence": claims["counter"]["added"]}

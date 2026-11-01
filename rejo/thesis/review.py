"""The analyst's decisions on a thesis, each one logged in `thesis_reviews` (who, when, why):

  approve / reject   a proposed version (a revision waits for the analyst; the parent stays live meanwhile)
  accept / dismiss   a kill-fact event (dismissing undoes its probability move with a new, versioned row)
  dispute            one belief update ("this evidence is not about this assumption"): its pillar move is reversed
  fork               copy a house thesis into the user's own workspace

Nothing is deleted: every reversal is a new belief_updates row, so the time machine shows what happened and why."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from rejo.auth import oid, uid
from rejo.beliefs.update import clamp, logit, sigmoid, thesis_p
from rejo.db import BeliefUpdate, Falsifier, Pillar, Thesis, ThesisClaim, ThesisEvent, ThesisReview, session


def _log(s, thesis_id: int, target: str, target_id: int | None, action: str, note: str = "") -> None:
    s.add(ThesisReview(thesis_id=thesis_id, user_id=uid(), target=target, target_id=target_id, action=action, note=note[:2000]))


async def approve(tid: int, note: str = "") -> dict:
    from rejo.thesis.build import supersede

    async with session() as s:
        t = await s.get(Thesis, tid)
        if t is None or t.status != "proposed":
            raise HTTPException(400, "only a proposed version can be approved")
        from rejo.auth import person
        from rejo.db import Org

        org = await s.get(Org, t.org_id) if t.org_id else None
        if org and (org.settings or {}).get("four_eyes") and (t.body or {}).get("published_by") == person():
            raise HTTPException(403, "four-eyes rule: a colleague other than the publisher must approve this version")
        parent_id = (t.body or {}).get("parent_id")
        parent = await s.get(Thesis, parent_id) if parent_id else None
        if parent is not None and parent.superseded_by is None:
            await supersede(s, parent.id, t.id)
        t.status = (t.body or {}).get("status_on_approve") or "active"
        ev_ids = ((t.body or {}).get("cause") or {}).get("event_ids") or []
        if ev_ids:
            await s.execute(update(ThesisEvent).where(ThesisEvent.id.in_(ev_ids)).values(reviewed=True))
        _log(s, t.id, "version", t.id, "approve", note)
        await s.commit()
        return {"ok": True, "thesis_id": t.id, "superseded": parent_id}


async def reject(tid: int, note: str = "") -> dict:
    async with session() as s:
        t = await s.get(Thesis, tid)
        if t is None or t.status != "proposed":
            raise HTTPException(400, "only a proposed version can be rejected")
        t.status = "rejected"
        await s.execute(update(Falsifier).where(Falsifier.thesis_id == t.id).values(status="retired"))
        _log(s, t.id, "version", t.id, "reject", note)
        parent_id = (t.body or {}).get("parent_id")
        if parent_id:
            _log(s, parent_id, "version", t.id, "reject", note)
        await s.commit()
        return {"ok": True, "thesis_id": parent_id}


async def event(event_id: int, action: str, note: str = "") -> dict:
    """accept: the kill fact stands. dismiss: it does not apply, and its direct move on the thesis is undone."""
    out: dict = {"ok": True, "reversed": 0}
    async with session() as s:
        e = await s.get(ThesisEvent, event_id)
        e.reviewed = True
        _log(s, e.thesis_id, "event", e.id, action, note)
        if action == "dismiss":
            u = await s.scalar(select(BeliefUpdate).where(BeliefUpdate.thesis_id == e.thesis_id, BeliefUpdate.source == "kill_fact",
                                                          BeliefUpdate.claim_id == e.claim_id))
            t = await s.get(Thesis, e.thesis_id)
            if u is not None and t is not None and t.p is not None:
                before = t.p
                after = clamp(sigmoid(logit(before) - u.log_lr))
                res = await s.execute(insert(BeliefUpdate).values(
                    thesis_id=t.id, pillar_id=None, claim_id=e.claim_id, direction=-u.direction, log_lr=round(-u.log_lr, 4),
                    p_before=before, p_after=after, thesis_p_before=before, thesis_p_after=after,
                    rationale=f"kill fact dismissed by the analyst: {note}"[:600], source="review",
                ).on_conflict_do_nothing(constraint="uq_belief_update").returning(BeliefUpdate.id))
                if res.first() is not None:
                    t.p_prior = clamp(sigmoid(logit(t.p_prior or before) - u.log_lr))
                    t.p = after
                    out["reversed"] = 1
                    out["p"] = after
        await s.commit()
    return out


async def dispute(update_id: int, note: str = "") -> dict:
    """Reverse one pillar move. The disputed row stays; a `dispute` row undoes it."""
    async with session() as s:
        u = await s.get(BeliefUpdate, update_id)
        if u is None or u.pillar_id is None or u.source not in ("evidence", "reverify"):
            raise HTTPException(400, "only an evidence move on a pillar can be disputed")
        t = await s.get(Thesis, u.thesis_id)
        from rejo.thesis.access import can_edit

        if not can_edit(t):
            raise HTTPException(403, "house theses are read-only: fork it to dispute its evidence")
        pl = await s.get(Pillar, u.pillar_id)
        pillars = (await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id))).all()
        before, tp_before = pl.p, t.p
        pl.p = clamp(sigmoid(logit(pl.p) - u.log_lr))
        t.p = thesis_p(t.p_prior or t.p, pillars)
        res = await s.execute(insert(BeliefUpdate).values(
            thesis_id=t.id, pillar_id=pl.id, claim_id=u.claim_id, direction=-u.direction, log_lr=round(-u.log_lr, 4),
            p_before=before, p_after=pl.p, thesis_p_before=tp_before, thesis_p_after=t.p,
            rationale=f"disputed by the analyst: {note}"[:600], source="dispute",
        ).on_conflict_do_nothing(constraint="uq_belief_update").returning(BeliefUpdate.id))
        if res.first() is None:
            raise HTTPException(409, "already disputed")
        _log(s, t.id, "belief_update", u.id, "dispute", note)
        await s.commit()
        return {"ok": True, "thesis_p": t.p, "pillar_p": pl.p}


async def fork(tid: int, to: str = "org", org_id: int | None = None) -> dict:
    """A copy of a house thesis: same claim, pillars (at their current probabilities), falsifiers, evidence. `to=org`
    puts it in the company (a shared document); `to=private` in the user's own drafts. `org_id` lets the platform
    admin seed a company that is not their own."""
    async with session() as s:
        src = await s.get(Thesis, tid)
        if src is None or src.visibility != "house":
            raise HTTPException(400, "only house theses can be forked")
        t = Thesis(question=src.question, title=src.title, claim=src.claim, stance=src.stance, confidence=src.confidence,
                   status="active" if src.status in ("active", "needs_review", "draft") else "draft", body={
                       **(src.body or {}), "forked_from": src.id, "auto": None}, priced_in=src.priced_in, as_of=src.as_of,
                   p=src.p, p_prior=src.p, horizon=src.horizon, author="me", user_id=uid(),
                   org_id=org_id if org_id is not None else oid(), visibility="private" if to == "private" else "org",
                   outcome=src.outcome, resolution_metric=src.resolution_metric, version=1)
        s.add(t)
        await s.flush()
        t.lineage_id = t.id
        for p in (await s.scalars(select(Pillar).where(Pillar.thesis_id == src.id).order_by(Pillar.idx))).all():
            s.add(Pillar(thesis_id=t.id, idx=p.idx, text=p.text, p_prior=p.p, p=p.p, entity_ids=p.entity_ids,
                         metric_key=p.metric_key))
        for f in (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == src.id, Falsifier.status == "open"))).all():
            s.add(Falsifier(thesis_id=t.id, description=f.description, entities=f.entities, entity_ids=f.entity_ids,
                            metric=f.metric, comparator=f.comparator, threshold=f.threshold, effect=f.effect))
        for tc in (await s.scalars(select(ThesisClaim).where(ThesisClaim.thesis_id == src.id))).all():
            s.add(ThesisClaim(thesis_id=t.id, claim_id=tc.claim_id, role=tc.role, note=tc.note))
        s.add(ThesisEvent(thesis_id=t.id, kind="created", detail=f"forked from house thesis #{src.id}"))
        _log(s, t.id, "thesis", src.id, "note", f"forked from house thesis #{src.id}")
        await s.commit()
        return {"thesis_id": t.id}


async def history(tid: int) -> list[dict]:
    async with session() as s:
        t = await s.get(Thesis, tid)
        lineage = (await s.scalars(select(Thesis.id).where(Thesis.lineage_id == t.lineage_id))).all() if t else [tid]
        rows = (await s.scalars(select(ThesisReview).where(ThesisReview.thesis_id.in_(lineage))
                                .order_by(ThesisReview.created_at.desc()))).all()
    return [{"id": r.id, "thesis_id": r.thesis_id, "user_id": r.user_id, "target": r.target, "target_id": r.target_id,
             "action": r.action, "note": r.note, "created_at": r.created_at} for r in rows]

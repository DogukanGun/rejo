"""Which claims may move a thesis. Primary records (filings, regulators, XBRL, the company's own IR site) pass
straight through. Everything else is staged until the verifier says SUPPORTED; CONTRADICTED is blocked; ATTRIBUTED_ONLY
and INSUFFICIENT stay visible but never move a probability.

`settings().verify_gate` off = shadow mode: gates and verdicts are recorded, and consumers ignore them."""

from __future__ import annotations

import logging

from sqlalchemy import select

from rejo.config import settings
from rejo.db import BeliefUpdate, Claim, Entity, Falsifier, Item, Pillar, Source, Thesis, session
from rejo.harness import jobs
from rejo.harness.origin import domain

log = logging.getLogger("rejo.harness")
PRIMARY_CHANNELS = {"Filings & IR", "Government & market data", "Prediction markets"}
PRIMARY_SOURCES = {"rejo:sec-xbrl", "rejo:market-data"}
ALLOWED = ("primary", "promoted")
LIVE = ["active", "needs_review", "draft"]


def is_primary(src: Source | None, item: Item | None, own_domains: set[str] | None) -> bool:
    """A primary record of the fact itself. Tier-A commentators and X accounts are not primary, however good."""
    if src is not None and (src.id in PRIMARY_SOURCES or src.channel in PRIMARY_CHANNELS):
        return True
    if item is not None and item.kind in ("filing", "regulation"):
        return True
    return bool(item is not None and own_domains and item.url and domain(item.url) in own_domains)


def allowed(c: Claim) -> bool:
    """May this claim move a thesis right now? Claims from before the harness (gate None) keep the old rule."""
    if not settings().verify_gate:
        return True
    if c.gate is None:
        return c.status == "verified"
    return c.gate in ALLOWED


def allowed_sql():
    """The same rule as a SQL condition, for consumers that filter in the query."""
    from sqlalchemy import and_, or_, true

    if not settings().verify_gate:
        return true()
    return or_(Claim.gate.in_(ALLOWED), and_(Claim.gate.is_(None), Claim.status == "verified"))


async def stage(claim_ids: list[int]) -> dict:
    """Set the gate on new claims and queue verification for the staged ones that matter: those that would touch a
    live thesis pillar or kill fact, or that the scorer marked act / investigate."""
    from rejo.beliefs.update import candidate
    from rejo.harness.verify import POLICY_VERSION
    from rejo.thesis.monitor import metric_hit, text_candidate, TEXT_MATCH

    stats = {"primary": 0, "staged": 0, "queued": 0}
    if not claim_ids:
        return stats
    async with session() as s:
        rows = (await s.execute(select(Claim, Source, Item).join(Source, Source.id == Claim.source_id)
                                .join(Item, Item.id == Claim.item_id).where(Claim.id.in_(claim_ids)))).all()
        ent_ids = sorted({e for c, _, _ in rows for e in (c.entity_ids or [])})
        domains = dict((await s.execute(select(Entity.id, Entity.domain).where(Entity.id.in_(ent_ids)))).all()) if ent_ids else {}
        pillars = (await s.scalars(select(Pillar).join(Thesis, Thesis.id == Pillar.thesis_id).where(
            Thesis.superseded_by.is_(None), Thesis.status.in_(LIVE)))).all()
        falsifiers = (await s.scalars(select(Falsifier).join(Thesis, Thesis.id == Falsifier.thesis_id).where(
            Falsifier.status == "open", Thesis.status.in_(LIVE)))).all()
        todo = []
        for c, src, it in rows:
            if c.gate is not None:
                continue
            own = {domain(f"https://{d}") for e in (c.entity_ids or []) if (d := domains.get(e))}
            if is_primary(src, it, own):
                c.gate = "primary"
                stats["primary"] += 1
                continue
            c.gate = "staged"
            stats["staged"] += 1
            if c.decision == "discard" or c.metric_key == "market_prob":
                continue
            prio = 0
            if any(metric_hit(c, f) or text_candidate(c, f) >= TEXT_MATCH for f in falsifiers):
                prio = 30
            elif any(candidate(c, p) for p in pillars):
                prio = 20
            elif c.decision == "act":
                prio = 10
            elif c.decision != "investigate":
                continue
            todo.append((c.id, prio + int((c.score or 0) / 10)))
        await s.commit()
    for cid, prio in todo:
        if await jobs.enqueue("verify_claim", f"verify:{cid}:{POLICY_VERSION}", {"claim_id": cid}, priority=prio):
            stats["queued"] += 1
    return stats


async def apply_verdict(claim_id: int, verification_id: int, verdict: str) -> dict:
    """Record the verdict on the claim and move its gate. When the gate is live, a newly promoted claim runs through the
    belief engine and the kill-fact monitor; a claim that loses its promotion has its earlier moves reversed."""
    async with session() as s:
        c = await s.get(Claim, claim_id)
        if c is None:
            return {}
        before = c.gate
        c.verdict, c.verification_id = verdict, verification_id
        if c.gate != "primary":
            c.gate = {"SUPPORTED": "promoted", "CONTRADICTED": "blocked"}.get(verdict, "staged")
        if c.gate == "promoted" and before != "promoted":
            c.monitored = False  # let the kill-fact monitor see it now that it counts
        after = c.gate
        await s.commit()
    out = {"claim_id": claim_id, "gate_before": before, "gate": after}
    if not settings().verify_gate or before == after:
        return out
    if after == "promoted":
        from rejo.beliefs.update import apply

        out["beliefs"] = {k: v for k, v in (await apply([claim_id])).items() if k != "new"}
    elif before == "promoted":
        out["reversed"] = await reverse(claim_id, f"verification #{verification_id}: {verdict}")
    return out


async def reverse(claim_id: int, why: str) -> int:
    """Undo a claim's pillar moves with new `reverify` rows. The original rows stay: the history is versioned."""
    from sqlalchemy.dialects.postgresql import insert

    from rejo.beliefs.update import clamp, logit, sigmoid, thesis_p

    n = 0
    async with session() as s:
        ups = (await s.scalars(select(BeliefUpdate).where(BeliefUpdate.claim_id == claim_id,
                                                          BeliefUpdate.source == "evidence",
                                                          BeliefUpdate.pillar_id.is_not(None)))).all()
        for u in ups:
            t = await s.get(Thesis, u.thesis_id)
            pl = await s.get(Pillar, u.pillar_id)
            if t is None or pl is None or t.superseded_by is not None:
                continue
            pillars = (await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id))).all()
            before, tp_before = pl.p, t.p
            pl.p = clamp(sigmoid(logit(pl.p) - u.log_lr))
            t.p = thesis_p(t.p_prior or t.p, pillars)
            res = await s.execute(insert(BeliefUpdate).values(
                thesis_id=t.id, pillar_id=pl.id, claim_id=claim_id, direction=-u.direction, log_lr=round(-u.log_lr, 4),
                p_before=before, p_after=pl.p, thesis_p_before=tp_before, thesis_p_after=t.p,
                rationale=f"reversed: {why}"[:600], source="reverify",
            ).on_conflict_do_nothing(constraint="uq_belief_update").returning(BeliefUpdate.id))
            if res.first() is None:
                pl.p, t.p = before, tp_before
                continue
            n += 1
        await s.commit()
    return n

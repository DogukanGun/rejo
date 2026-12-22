"""The belief engine: evidence -> pillar log-odds -> thesis probability. Deterministic arithmetic, judged direction.

For each new claim (scored, not discarded, not unverified) dated after a live thesis:
  1. candidate pillars: shared entity, or metric match, or enough textual overlap (cheap, code);
  2. a cheap Grok judge decides bears_on_it / supports|contradicts / weak|moderate|strong;
  3. log LR = ln(base[strength]) x quality, capped at ±ln(3), where
       quality = score/100 x status weight (verified 1, derived .9, single .75, contradicted .45, stale .5)
                 x source reliability (learned, rejo/truth); a claim the harness verified (SUPPORTED) weighs as verified
     With the verification gate on, only primary or SUPPORTED claims are applied (rejo/harness/gate.py).
  4. pillar logit += sign x log LR (p kept in [0.02, 0.98]);
  5. thesis logit = prior logit + mean(pillar deltas) + 0.5 x min(pillar delta)   (soft weakest link).
Kill facts (falsifier events) move the thesis directly: kill_risk -ln3, revise -ln1.5, strengthen +ln1.5.
Every step is a belief_updates row: the explanation and the time machine.
"""

from __future__ import annotations

import asyncio

import logging
import math

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.db import BeliefUpdate, Claim, Pillar, Source, SourceReliability, Thesis, session
from rejo.evidence.score import similarity
from rejo.harness.gate import allowed
from rejo.thesis.models import PillarCheck

JUDGE_CONCURRENCY = 16
log = logging.getLogger(__name__)

BASE = {"weak": 1.2, "moderate": 1.6, "strong": 2.5}
STATUS_W = {"verified": 1.0, "derived": 0.9, "single_source": 0.75, "contradicted": 0.45, "stale": 0.5}
CAP = math.log(3)
KILL = {"kill_risk": -math.log(3), "revise": -math.log(1.5), "strengthen": math.log(1.5)}
TEXT_MATCH = 0.16

JUDGE = """You decide whether one new piece of evidence bears on one pillar (sub-belief) of an investment thesis, \
and in which direction. Tangential topical overlap is not enough: answer bears_on_it=false unless the evidence \
would genuinely change a careful analyst's confidence in this specific pillar. strength: strong = directly measures \
it or is a primary record; moderate = clear but indirect; weak = suggestive."""


def logit(p: float) -> float:
    p = min(0.98, max(0.02, p))
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def clamp(p: float) -> float:
    return round(min(0.98, max(0.02, p)), 4)


def log_lr(strength: str, score: float | None, status: str | None, reliability: float) -> float:
    quality = (score or 50) / 100 * STATUS_W.get(status or "single_source", 0.75) * (0.5 + reliability)
    return max(-CAP, min(CAP, math.log(BASE.get(strength, 1.2)) * quality * 1.5))


def thesis_p(prior: float, pillars: list[Pillar]) -> float:
    if not pillars:
        return clamp(prior)
    deltas = [logit(p.p) - logit(p.p_prior) for p in pillars]
    return clamp(sigmoid(logit(prior) + sum(deltas) / len(deltas) + 0.5 * min(deltas)))


def overlap(c: Claim, pl: Pillar) -> int:
    """Content words the claim shares with the pillar (a shared company name alone is not relevance)."""
    from rejo.evidence.score import tokens

    return len(tokens(c.text) & tokens(pl.text) - set().union(*(tokens(e) for e in (c.entities or []))))


def candidate(c: Claim, pl: Pillar) -> bool:
    if pl.metric_key and c.metric_key == pl.metric_key:
        return True
    if c.metric_key == "market_prob":  # prediction-market quotes inform priced-in, not pillars
        return False
    if pl.entity_ids and set(pl.entity_ids) & set(c.entity_ids or []):
        return overlap(c, pl) >= 1 and similarity(c.text, pl.text) >= TEXT_MATCH * 0.6
    return similarity(c.text, pl.text) >= TEXT_MATCH * 1.4


async def apply(claim_ids: list[int], judge: bool | None = None, thesis_ids: list[int] | None = None,
                max_judge: int | None = None, source: str = "evidence") -> dict:
    """Run new claims through every live thesis's pillars. Returns stats + the updates made (for events/brief).

    `thesis_ids` limits the run to those theses (a replay judges one thesis, not all); `max_judge` caps judge calls
    per thesis to the highest-scored candidates, still applied in date order."""
    judge = llm.available() if judge is None else judge
    stats = {"claims": len(claim_ids), "candidates": 0, "updates": 0, "new": []}
    if not claim_ids:
        return stats
    async with session() as s:
        tq = select(Thesis).where(Thesis.superseded_by.is_(None), Thesis.p.is_not(None),
                                  Thesis.status.in_(["active", "needs_review", "draft"]))
        if thesis_ids is not None:
            tq = tq.where(Thesis.id.in_(thesis_ids))
        theses = (await s.scalars(tq)).all()
        if not theses:
            return stats
        rel = dict((await s.execute(select(SourceReliability.source_id, SourceReliability.reliability))).all())
        rows = (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id).where(
            Claim.id.in_(claim_ids), Claim.decision.in_(["act", "investigate", "monitor"]),
            Claim.source_id != "rejo:company-signals",   # matched by metric only, never judged by a model (no spend)
            Claim.status.is_distinct_from("unverified")).order_by(Claim.as_of, Claim.id))).all()
        for t in theses:
            pillars = (await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id).order_by(Pillar.idx))).all()
            start = t.as_of or t.created_at.date()
            todo = []
            for c, src in rows:
                if not allowed(c):  # staged by the evidence harness: waits for its verdict
                    continue
                # A replay thesis saw everything up to its cutoff; a live one everything before it was written.
                if (t.as_of and c.as_of <= t.as_of) or c.as_of < start or (not t.as_of and c.created_at <= t.created_at):
                    continue
                todo += [(c, src, pl) for pl in pillars if candidate(c, pl)]
            stats["candidates"] += len(todo)
            if max_judge is not None and len(todo) > max_judge:
                keep = {id(x) for x in sorted(todo, key=lambda x: (-overlap(x[0], x[2]), -(x[0].score or 0)))[:max_judge]}
                todo = [x for x in todo if id(x) in keep]
            if not judge:
                continue
            sem = asyncio.Semaphore(JUDGE_CONCURRENCY)

            async def check(c, src, pl, t=t, sem=sem):
                async with sem:
                    try:
                        return await llm.structured(PillarCheck, system=JUDGE, tier="bulk", effort="low", max_tokens=600,
                                                    user=f"Thesis: {t.claim}\nPillar: {pl.text}\n\nNew evidence:\n"
                                                         + llm.source_block(f"{c.text}\nquote: {c.quote}", source=src.name, date=c.as_of))
                    except llm.LLMError as exc:
                        log.info("pillar judge skipped: %s", exc)
                        return None

            # Judge in parallel; apply strictly in date order, since each update moves the probability the next one starts from.
            verdicts = await asyncio.gather(*(check(c, src, pl) for c, src, pl in todo))
            for (c, src, pl), v in zip(todo, verdicts):
                if v is None or not v.bears_on_it or v.direction not in ("supports", "contradicts"):
                    continue
                sign = 1 if v.direction == "supports" else -1
                status = "verified" if c.verdict == "SUPPORTED" else c.status
                llr = log_lr(v.strength, c.score, status, rel.get(src.id, 0.5))
                before, tp_before = pl.p, t.p
                pl.p = clamp(sigmoid(logit(pl.p) + sign * llr))
                t.p = thesis_p(t.p_prior or t.p, pillars)
                res = await s.execute(insert(BeliefUpdate).values(
                    thesis_id=t.id, pillar_id=pl.id, claim_id=c.id, direction=sign, log_lr=round(sign * llr, 4),
                    p_before=before, p_after=pl.p, thesis_p_before=tp_before, thesis_p_after=t.p,
                    rationale=f"{v.strength} {v.direction}: {v.explanation}"[:600], source=source,
                ).on_conflict_do_nothing(constraint="uq_belief_update").returning(BeliefUpdate.id))
                if res.first() is None:  # already applied (idempotent): undo the in-memory move
                    pl.p, t.p = before, tp_before
                    continue
                stats["updates"] += 1
                stats["new"].append({"thesis_id": t.id, "pillar_id": pl.id, "claim_id": c.id,
                                     "p_before": tp_before, "p_after": t.p, "pillar": pl.text[:120]})
        await s.commit()
    return stats


async def apply_kill_fact(thesis_id: int, claim_id: int | None, effect: str, detail: str) -> dict | None:
    """A falsifier event moves the thesis directly."""
    if effect not in KILL:
        return None
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        if t is None or t.p is None:
            return None
        before = t.p
        after = clamp(sigmoid(logit(before) + KILL[effect]))
        res = await s.execute(insert(BeliefUpdate).values(
            thesis_id=t.id, pillar_id=None, claim_id=claim_id, direction=1 if KILL[effect] > 0 else -1,
            log_lr=round(KILL[effect], 4), p_before=before, p_after=after, thesis_p_before=before, thesis_p_after=after,
            rationale=f"kill fact {effect}: {detail}"[:600], source="kill_fact",
        ).on_conflict_do_nothing(constraint="uq_belief_update").returning(BeliefUpdate.id))
        if res.first() is None:
            return None
        # Shift the prior too so later pillar aggregation keeps the kill-fact move.
        t.p_prior = clamp(sigmoid(logit(t.p_prior or before) + KILL[effect]))
        t.p = after
        await s.commit()
        return {"thesis_id": t.id, "claim_id": claim_id, "p_before": before, "p_after": after, "effect": effect}

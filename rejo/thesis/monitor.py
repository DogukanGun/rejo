"""The monitoring loop: every newly scored claim is checked against every open falsifier.

Match rules, cheapest and most certain first (each event records which fired):
  metric        same metric (and an overlapping entity, when the falsifier names any) and the
                comparator holds on the claim's value  -> the falsifier is triggered outright
  entity+text   overlapping entities and enough textual overlap with the falsifier description;
                confirmed by a cheap Grok judge when an API key is configured, otherwise recorded as
                unconfirmed for a human to look at
Only claims dated after the thesis (or its replay cutoff) count, and a thesis's own
evidence never triggers its own falsifiers.
"""

from __future__ import annotations

import asyncio
import logging
import operator

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.db import Claim, Falsifier, Source, Thesis, ThesisClaim, ThesisEvent, session
from rejo.evidence.score import similarity
from rejo.harness.gate import allowed
from rejo.thesis.models import FalsifierCheck

log = logging.getLogger(__name__)

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq}
TEXT_MATCH = 0.18
JUDGE_CONCURRENCY = 16
# Reported numbers and market data match kill facts by metric and threshold only, never by text overlap.
NUMERIC_SOURCES = ("rejo:sec-xbrl", "rejo:market-data", "rejo:chain-data", "rejo:company-signals")

JUDGE_SYSTEM = """You decide whether one new piece of evidence bears on a falsifier of an investment thesis. \
A falsifier is an observable development that would show the thesis is wrong (kill_risk), needs revising \
(revise), or confirm it (strengthen). Answer bears_on_it=false unless the evidence is genuinely about the same \
development; tangential topical overlap is not enough."""


def metric_hit(c: Claim, f: Falsifier) -> bool:
    if not (f.metric and c.metric and c.metric == f.metric and c.value is not None):
        return False
    if f.entity_ids and not set(f.entity_ids) & set(c.entity_ids or []):
        return False
    if f.comparator in OPS and f.threshold is not None:
        from rejo.quant.units import normalise

        # News says "75" (%) or "71" ($bn); the falsifier says 0.65 or 3e10. Compare on one scale.
        return OPS[f.comparator](normalise(c.value, c.unit, f.threshold)[0], f.threshold)
    return True  # qualitative falsifier on a metric: any new reading is relevant


def text_candidate(c: Claim, f: Falsifier) -> float:
    if f.entity_ids and not set(f.entity_ids) & set(c.entity_ids or []):
        return 0.0
    return similarity(c.text, f.description)


async def run(limit: int = 2000, judge: bool | None = None) -> dict[str, int]:
    judge = llm.available() if judge is None else judge
    stats = {"claims": 0, "events": 0, "triggered": 0, "new_events": []}
    async with session() as s:
        falsifiers = (await s.execute(
            select(Falsifier, Thesis).join(Thesis, Thesis.id == Falsifier.thesis_id)
            .where(Falsifier.status == "open", Thesis.status.in_(["active", "needs_review", "draft"])))).all()
        own = {(tc.thesis_id, tc.claim_id) for tc in (await s.scalars(select(ThesisClaim))).all()}
        claims = (await s.execute(
            select(Claim, Source).join(Source, Source.id == Claim.source_id)
            .where(Claim.monitored.is_(False), Claim.score.is_not(None)).order_by(Claim.id).limit(limit))).all()
        # Judge every text candidate up front, in parallel; the loop below then decides in claim order.
        verdicts: dict[tuple[int, int], object] = {}
        if judge:
            todo = [(c, src, f, t) for c, src in claims if c.decision != "discard" and allowed(c) for f, t in falsifiers
                    if (c.as_of > t.as_of if t.as_of else c.created_at > t.created_at) and (t.id, c.id) not in own
                    and not metric_hit(c, f) and not c.source_id.startswith(NUMERIC_SOURCES)
                    and text_candidate(c, f) >= TEXT_MATCH]
            sem = asyncio.Semaphore(JUDGE_CONCURRENCY)

            async def check(c, src, f, t):
                async with sem:
                    try:
                        return await llm.structured(
                            FalsifierCheck, system=JUDGE_SYSTEM, tier="bulk", effort="low", max_tokens=1500,
                            user=f"Thesis: {t.claim}\nFalsifier ({f.effect}): {f.description}\n\nNew evidence:\n"
                                 + llm.source_block(f"{c.text}\nquote: {c.quote}", source=src.name, date=c.as_of))
                    except llm.LLMError as exc:  # includes BudgetExceeded: fall back to unconfirmed
                        log.warning("judge failed: %s", exc)
                        return None

            for (c, _, f, _), v in zip(todo, await asyncio.gather(*(check(*x) for x in todo))):
                verdicts[(c.id, f.id)] = v
        for c, src in claims:
            c.monitored = True
            stats["claims"] += 1
            if c.decision == "discard" or not allowed(c):  # a staged claim is re-monitored once it is promoted
                continue
            for f, t in falsifiers:
                # Replay theses react to evidence dated after their cutoff; live ones to evidence that
                # arrived after they were written.
                after = c.as_of > t.as_of if t.as_of else c.created_at > t.created_at
                if not after or (t.id, c.id) in own:
                    continue
                kind, match, detail = None, None, ""
                if metric_hit(c, f):
                    kind, match = f.effect, "metric"
                    detail = f"{c.metric}={c.value}{c.unit or ''} vs {f.comparator or ''}{f.threshold if f.threshold is not None else ''}"
                elif not c.source_id.startswith(NUMERIC_SOURCES) and (sim := text_candidate(c, f)) >= TEXT_MATCH:
                    if judge:
                        v = verdicts.get((c.id, f.id))
                        if v is not None and (not v.bears_on_it or v.effect == "none"):
                            continue
                        kind = v.effect if v else f.effect
                        match = "entity+text (judged)" if v else "entity+text (unconfirmed)"
                        detail = v.explanation if v else f"similarity {sim:.2f}"
                    else:
                        kind, match, detail = f.effect, "entity+text (unconfirmed)", f"similarity {sim:.2f}"
                if kind is None:
                    continue
                res = await s.execute(insert(ThesisEvent).values(
                    thesis_id=t.id, falsifier_id=f.id, claim_id=c.id, kind=kind, match=match, detail=detail[:1000],
                ).on_conflict_do_nothing(constraint="uq_event_falsifier_claim").returning(ThesisEvent.id))
                row = res.first()
                if row is None:
                    continue
                stats["events"] += 1
                stats["new_events"].append({"thesis_id": t.id, "event_id": row[0], "effect": kind, "claim_id": c.id,
                                            "match": match})
                if kind in ("kill_risk", "revise") and t.status == "active":
                    t.status = "needs_review"
                if match == "metric" and kind != "strengthen":
                    f.status = "triggered"
                    stats["triggered"] += 1
        await s.commit()
    from rejo.beliefs.update import apply_kill_fact

    for ev in stats["new_events"]:
        moved = await apply_kill_fact(ev["thesis_id"], ev["claim_id"], ev["effect"], ev.get("match") or "")
        if moved:
            ev["p_before"], ev["p_after"] = moved["p_before"], moved["p_after"]
    return stats

"""Ready topic -> one falsifiable investment question (cheap model), or an honest decline."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select

from rejo import llm
from rejo.db import Claim, Ripple, Source, Thesis, session
from rejo.evidence.score import tokens

SYSTEM = """You run the idea desk of a public-equity research team that covers every sector (GICS) and the macro. \
Evidence on one topic has piled up. Decide whether it supports a real \
investment thesis, and if so write the ONE research question the thesis should answer.

A good question: names the company/sector, names the quantity that decides it — prefer the KPIs of the company's \
industry listed with the evidence (e.g. trial readouts for pharma, NIM for banks, crack spreads for refiners) — has a horizon (6-24 months), and has a direction you could bet on. It must follow \
from the evidence shown, not from general knowledge. Avoid questions already covered by the existing theses listed.

Decline (worth_writing=false) when the evidence is mostly product chatter, announcements without economic \
consequence, or too scattered to support a bet."""


class ThesisQuestion(BaseModel):
    worth_writing: bool
    question: str = Field(description="the research question, one sentence, with horizon and deciding quantity")
    why_now: str = Field(description="one sentence: what in the recent evidence makes this the moment")
    entities: list[str] = Field(default_factory=list)


async def write(topic, *, as_of: date | None = None, enforce_budget: bool = True) -> ThesisQuestion:
    async with session() as s:
        rows = (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id)
                                .where(Claim.id.in_(topic.claim_ids[:25])).order_by(Claim.score.desc().nulls_last()))).all()
        existing = (await s.scalars(select(Thesis).where(Thesis.superseded_by.is_(None),
                                                         Thesis.status.in_(["active", "needs_review", "draft"])))).all()
        rip = []
        if topic.kind == "ripple":
            rip = (await s.execute(select(Ripple.explanation).where(Ripple.to_entity == topic.entity_ids[0])
                                   .order_by(Ripple.created_at.desc()).limit(8))).scalars().all()
    ev = "\n".join(f"#{c.id} | {c.as_of} | {src.name} (tier {src.tier or 'U'}) | {c.decision} | {c.text}" for c, src in rows)
    from rejo.notes import context as notes_context

    known = "" if as_of else await notes_context.for_entities(topic.entity_ids, budget_chars=4000, edges_per_entity=2)
    industry = await industry_block(topic.entity_ids)
    st = topic.stats
    user = (f"Topic: {topic.label}" + (f" (metric {topic.metric_key})" if topic.metric_key else "")
            + (f"\nToday is {as_of}." if as_of else "")
            + f"\nEvidence base: {st['strong']} act/investigate claims from {st['sources']} sources in 30 days, "
              f"{st['trusted']} verified or primary; momentum {st['momentum']}x the 30-day rate."
            + ("\nRead-across reaching it:\n" + "\n".join(f"- {r}" for r in rip) if rip else "")
            + (f"\n\nIndustry (value chain and KPIs):\n{industry}" if industry else "")
            + (f"\n\nWhat rejo already knows (living notes):\n{known}" if known else "")
            + "\n\nExisting theses (do not duplicate):\n" + ("\n".join(f"- {t.title}: {t.question}" for t in existing) or "- none")
            + "\n\n" + llm.source_block(ev, kind="claims"))
    return await llm.structured(ThesisQuestion, system=SYSTEM, user=user, tier="bulk", effort="low", max_tokens=1200,
                                enforce_budget=enforce_budget)


async def industry_block(entity_ids: list[int]) -> str:
    """The value chain and KPI vocabulary of the industries these companies belong to."""
    from sqlalchemy import text as _t

    from rejo.industry.chains import prompt_block

    if not entity_ids:
        return ""
    async with session() as s:
        slugs = [i for (i,) in (await s.execute(_t("""SELECT DISTINCT industry FROM entities WHERE id = ANY(:i)
            AND industry IS NOT NULL"""), {"i": list(entity_ids)})).all()]
    return prompt_block(slugs[:3])


DUP = 0.4
# Question boilerplate: two questions sharing only these are not the same question.
GENERIC = set("""will within next months month year years exceed reach grow growth revenue annualized run rate
run-rate share total driven driving by end through least more than over above below percent yoy qoq data center
ai investment thesis""".split())


def _jac(a: str, b: str) -> float:
    ta, tb = tokens(a) - GENERIC, tokens(b) - GENERIC
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


async def duplicate_of(question: str, entity_ids: list[int] | None = None, as_of: date | None = None) -> int | None:
    """A live thesis on the same entity asking (nearly) the same thing."""
    from rejo.db import Falsifier, Pillar

    async with session() as s:
        q = select(Thesis).where(Thesis.superseded_by.is_(None), Thesis.status.in_(["active", "needs_review", "draft"]))
        for t in (await s.scalars(q)).all():
            if as_of and t.as_of != as_of and t.as_of is not None:
                continue
            if entity_ids:
                ents = set()
                for ids in (await s.scalars(select(Pillar.entity_ids).where(Pillar.thesis_id == t.id))).all():
                    ents |= set(ids or [])
                for ids in (await s.scalars(select(Falsifier.entity_ids).where(Falsifier.thesis_id == t.id))).all():
                    ents |= set(ids or [])
                key = ((t.body or {}).get("auto") or {}).get("topic_key", "")
                ents |= {int(x) for x in key.split(":")[1:2] if x.isdigit()}
                if not ents & set(entity_ids):
                    continue
            if max(_jac(question, t.question or ""), _jac(question, t.title or "")) >= DUP:
                return t.id
    return None

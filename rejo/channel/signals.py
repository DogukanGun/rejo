"""What the chain is saying right now: recent claims from a company's customers and suppliers (capex plans, guidance,
lead times, pricing) read as a directional demand signal for the company's next quarter.

One cheap model call per company, cached by input. Every signal must cite a claim it was shown; anything else is
dropped. Signals move the implied number only through a small, capped nudge (see `nudge`), and are always shown
separately from the statistical estimate."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import text

from rejo import llm

DAYS = 45
MAX_CLAIMS = 20
NUDGE_SHARE = 0.5   # at most half of the backtest error, in growth units


class Signal(BaseModel):
    claim_id: int
    direction: Literal[-1, 0, 1] = Field(description="+1 more demand for the TARGET next quarter, -1 less, 0 no read")
    strength: float = Field(ge=0, le=1, description="how directly this bears on the target's revenue next quarter")
    reason: str = Field(description="one short sentence, naming the company and the number")


class SignalsOut(BaseModel):
    signals: list[Signal]


SYSTEM = """You read evidence about a company's customers and suppliers and judge what it implies for the TARGET
company's revenue in its next reported quarter, relative to its recent trend.
- Customer capex up, customer guidance raised, longer lead times, supply tightness, price increases on what the target
  sells: +1. Cuts, pauses, inventory digestion, order push-outs, share loss to a rival: -1. Unrelated: 0.
- Judge only from the claim text. Cite the claim id. Do not invent numbers."""


async def recent_claims(s, target_id: int, driver_ids: list[int]) -> list[dict]:
    if not driver_ids:
        return []
    rows = (await s.execute(text("""
        SELECT c.id, c.text, c.as_of, c.score, c.entity_ids, src.name src_name
        FROM claims c JOIN sources src ON src.id = c.source_id
        WHERE c.entity_ids && CAST(:d AS int[]) AND c.created_at > now() - make_interval(days => :days)
          AND c.decision IN ('act', 'investigate') AND c.source_id NOT IN ('rejo:market-data','rejo:company-signals')
        ORDER BY c.score DESC NULLS LAST, c.as_of DESC LIMIT :n"""), {"d": driver_ids, "days": DAYS, "n": MAX_CLAIMS})).mappings().all()
    return [dict(r) for r in rows]


async def judge(target: str, relations: dict[int, str], claims: list[dict], enforce_budget: bool = True) -> list[dict]:
    if not claims:
        return []
    lines = "\n".join(f"[C{c['id']}] ({relations.get(next((e for e in c['entity_ids'] if e in relations), -1), 'linked')}; "
                      f"{c['src_name']}, {c['as_of']}) {c['text']}" for c in claims)
    out = await llm.structured(SignalsOut, system=SYSTEM, tier="bulk", effort="low", max_tokens=1800, enforce_budget=enforce_budget,
                               user=f"TARGET: {target}\n\nEvidence from its customers and suppliers:\n{lines}")
    allowed = {c["id"]: c for c in claims}
    return [{**sg.model_dump(), "text": allowed[sg.claim_id]["text"], "as_of": str(allowed[sg.claim_id]["as_of"])}
            for sg in out.signals if sg.claim_id in allowed and sg.direction != 0]


def nudge(signals: list[dict], err: float) -> float:
    """Net signal, averaged over at least 3 so one claim cannot swing it, times half the backtest error."""
    if not signals or not err:
        return 0.0
    net = sum(sg["direction"] * sg["strength"] for sg in signals) / max(3, len(signals))
    return max(-1.0, min(1.0, net)) * NUDGE_SHARE * err

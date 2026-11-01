"""Evidence confidence: how good the evidence under a thesis is, measured from the evidence itself. It is kept apart
from the thesis probability (a bet on a defined outcome) and never mixed into it.

  quality    share of supporting claims that are primary records or verified against an original source
  origins    independent origins among them (reprints of one wire story count once), saturating at 5
  freshness  share not older than 18 months
  addressed  contradicting evidence the audit found that the thesis does not address counts against it

score = 0.4 quality + 0.3 origins + 0.2 freshness + 0.1 addressed; strong >= 0.7, moderate >= 0.45, else thin."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from rejo.db import Claim, Item, Source, Thesis, ThesisClaim, session
from rejo.harness.gate import is_primary
from rejo.truth.checks import origin_of

STALE_DAYS = 548


async def evidence_confidence(tid: int) -> dict:
    async with session() as s:
        t = await s.get(Thesis, tid)
        rows = (await s.execute(select(ThesisClaim.role, Claim, Source, Item).join(Claim, Claim.id == ThesisClaim.claim_id)
                                .join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
                                .where(ThesisClaim.thesis_id == tid))).all()
    sup = [(c, src, it) for role, c, src, it in rows if role == "support"]
    counter = [c for role, c, _, _ in rows if role == "counter"]
    if not sup:
        return {"score": 0.0, "label": "thin", "parts": {"n_support": 0, "n_counter": len(counter)}}
    good = sum(1 for c, src, it in sup if c.gate in ("primary", "promoted") or c.verdict == "SUPPORTED"
               or is_primary(src, it, None) or c.status == "verified")
    origins = len({origin_of(src.id, it.url, (it.body or "")[:6000]) for c, src, it in sup})
    fresh = sum(1 for c, _, _ in sup if (date.today() - c.as_of).days <= STALE_DAYS)
    unaddressed = len(((t.body or {}).get("audit") or {}).get("contradicted_by") or []) if t else 0
    parts = {"n_support": len(sup), "n_counter": len(counter), "quality": round(good / len(sup), 3),
             "origins": origins, "freshness": round(fresh / len(sup), 3), "unaddressed_contradictions": unaddressed}
    addressed = 1 - unaddressed / max(1, unaddressed + len(counter))
    score = 0.4 * parts["quality"] + 0.3 * min(1.0, origins / 5) + 0.2 * parts["freshness"] + 0.1 * addressed
    return {"score": round(score, 3), "label": "strong" if score >= 0.7 else "moderate" if score >= 0.45 else "thin",
            "parts": parts}

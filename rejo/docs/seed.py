"""A thesis version as a ProseMirror document (the starting state of its living document)."""

from __future__ import annotations

from sqlalchemy import select

from rejo.db import Falsifier, Pillar, Thesis, session

SECTIONS = {"claim": "Claim", "outcome": "Outcome", "why": "Why (mechanism)", "pillars": "Pillars: all must hold",
            "kills": "Kill facts: what would prove it wrong", "risks": "Risks and counter-evidence", "gaps": "Gaps"}


def text(s: str) -> list[dict]:
    return [{"type": "text", "text": s}] if s else []


def heading(s: str, level: int = 2) -> dict:
    return {"type": "heading", "attrs": {"level": level}, "content": text(s)}


def para(content: list[dict]) -> dict:
    return {"type": "paragraph", "content": content} if content else {"type": "paragraph"}


def cited(s: str, ids: list[int]) -> list[dict]:
    return text(s) + [x for i in ids for x in (text(" ") + [{"type": "citation", "attrs": {"claimId": int(i)}}])]


def bullets(items: list[list[dict]]) -> dict:
    return {"type": "bulletList", "content": [{"type": "listItem", "content": [para(c)]} for c in items] or
            [{"type": "listItem", "content": [para([])]}]}


async def seed(tid: int) -> dict:
    async with session() as s:
        t = await s.get(Thesis, tid)
        pls = (await s.scalars(select(Pillar).where(Pillar.thesis_id == tid).order_by(Pillar.idx))).all()
        fs = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == tid, Falsifier.status != "retired"))).all()
    d = (t.body or {}).get("draft") or {}
    content = [
        heading(t.title or "Untitled thesis", 1),
        heading(SECTIONS["claim"]), para(text(t.claim or "")),
        heading(SECTIONS["outcome"]),
        {"type": "outcome", "attrs": {"by": t.horizon.isoformat() if t.horizon else None}, "content": text(t.outcome or "")},
        heading(SECTIONS["why"]), bullets([cited(m.get("text", ""), m.get("claim_ids", [])) for m in d.get("mechanism", [])]),
        heading(SECTIONS["pillars"]),
        *[{"type": "pillar", "attrs": {"p": round(p.p, 3), "metric": p.metric_key}, "content": text(p.text)} for p in pls],
        heading(SECTIONS["kills"]),
        *[{"type": "killFact", "attrs": {"effect": f.effect, "metric": f.metric, "comparator": f.comparator,
                                         "threshold": f.threshold}, "content": text(f.description)} for f in fs],
        heading(SECTIONS["risks"]), bullets([cited(r.get("text", ""), r.get("claim_ids", [])) for r in d.get("risks", [])]
                                            + [cited(c.get("why", ""), [c["claim_id"]]) for c in d.get("counter", [])]),
        heading(SECTIONS["gaps"]), bullets([text(g) for g in d.get("gaps", [])]),
    ]
    return {"type": "doc", "content": content}

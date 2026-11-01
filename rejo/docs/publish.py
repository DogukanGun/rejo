"""Publish a thesis document as a new, proposed thesis version. The document is the analysts' text; the version is
what rejo monitors: its claim, outcome, pillars (each with a probability), kill facts and cited evidence.

Pillars keep their probability when their text still matches the previous version's (rejo/thesis/diff._pair); a new
pillar takes the probability written on it, else 0.5. The thesis probability stays where the evidence left it.
Approval follows the normal flow (rejo/thesis/review.approve); with the company's four-eyes setting, someone other than
the publisher must approve."""

from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select

from rejo.auth import person
from rejo.beliefs.update import clamp
from rejo.db import Claim, Falsifier, Pillar, Thesis, ThesisClaim, ThesisDoc, ThesisEvent, session
from rejo.docs.seed import SECTIONS
from rejo.thesis.diff import _pair

COUNTER_SECTIONS = {SECTIONS["risks"].lower(), "risks", "counter-evidence", "counter evidence"}
OPS = {"<", "<=", ">", ">=", "=="}
EFFECTS = {"kill_risk", "revise", "strengthen"}


def plain(node: dict) -> str:
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "citation":
        return ""
    return "".join(plain(c) for c in node.get("content") or []).strip()


def citations(node: dict) -> list[int]:
    out = []
    if node.get("type") == "citation" and (node.get("attrs") or {}).get("claimId") is not None:
        out.append(int(node["attrs"]["claimId"]))
    for c in node.get("content") or []:
        out += citations(c)
    return out


def parse(doc: dict) -> dict:
    """Document JSON -> the structured thesis. Sections are found by their headings; unknown sections are free text."""
    out = {"title": None, "claim": [], "outcome": None, "by": None, "mechanism": [], "risks": [], "gaps": [],
           "pillars": [], "kills": [], "support": set(), "counter": set()}
    section = None
    for n in doc.get("content") or []:
        t = n.get("type")
        if t == "heading":
            h = plain(n)
            if (n.get("attrs") or {}).get("level") == 1 and out["title"] is None:
                out["title"] = h
                continue
            section = h.lower()
            continue
        if t == "pillar":
            a = n.get("attrs") or {}
            out["pillars"].append({"text": plain(n), "p": a.get("p"), "metric": a.get("metric")})
            out["support"].update(citations(n))
            continue
        if t == "killFact":
            a = n.get("attrs") or {}
            out["kills"].append({"description": plain(n), "effect": a.get("effect") if a.get("effect") in EFFECTS else "kill_risk",
                                 "metric": a.get("metric") or None,
                                 "comparator": a.get("comparator") if a.get("comparator") in OPS else None,
                                 "threshold": a.get("threshold")})
            continue
        if t == "outcome":
            out["outcome"] = plain(n) or None
            out["by"] = (n.get("attrs") or {}).get("by")
            continue
        counter = section in COUNTER_SECTIONS
        items = ([li for li in n.get("content") or []] if t in ("bulletList", "orderedList") else [n])
        for it in items:
            txt, ids = plain(it), citations(it)
            if not txt and not ids:
                continue
            (out["counter"] if counter else out["support"]).update(ids)
            if section == SECTIONS["claim"].lower():
                out["claim"].append(txt)
            elif section == SECTIONS["why"].lower():
                out["mechanism"].append({"text": txt, "claim_ids": ids})
            elif counter:
                out["risks"].append({"text": txt, "claim_ids": ids})
            elif section == SECTIONS["gaps"].lower():
                out["gaps"].append(txt)
    out["claim"] = " ".join(out["claim"]).strip()
    out["support"] -= out["counter"]
    return out


async def publish(lineage_id: int, note: str = "") -> Thesis:
    async with session() as s:
        doc = await s.get(ThesisDoc, lineage_id)
        if doc is None or not doc.json:
            raise HTTPException(400, "the document is empty")
        parent = await s.scalar(select(Thesis).where(Thesis.lineage_id == lineage_id, Thesis.superseded_by.is_(None),
                                                     Thesis.status.notin_(["proposed", "rejected"]))
                                .order_by(Thesis.version.desc()).limit(1))
        if parent is None:
            raise HTTPException(400, "no live version to revise")
        d = parse(doc.json)
        if not d["claim"] or not d["pillars"]:
            raise HTTPException(400, "a thesis needs a claim and at least one pillar")
        top = await s.scalar(select(Thesis.version).where(Thesis.lineage_id == lineage_id).order_by(Thesis.version.desc()).limit(1))
        try:
            horizon = date.fromisoformat(d["by"]) if d["by"] else parent.horizon
        except ValueError:
            horizon = parent.horizon
        draft = {**((parent.body or {}).get("draft") or {}), "title": d["title"] or parent.title, "claim": d["claim"],
                 "mechanism": d["mechanism"], "risks": d["risks"], "gaps": d["gaps"]}
        t = Thesis(question=parent.question, title=(d["title"] or parent.title)[:300], claim=d["claim"], stance=parent.stance,
                   confidence=parent.confidence, p=parent.p, p_prior=parent.p_prior, horizon=horizon,
                   status="proposed", as_of=parent.as_of, priced_in=parent.priced_in, author="team",
                   user_id=parent.user_id, org_id=parent.org_id, visibility=parent.visibility, outcome=d["outcome"],
                   resolution_metric=parent.resolution_metric, version=(top or parent.version) + 1, lineage_id=lineage_id,
                   body={**(parent.body or {}), "draft": draft, "parent_id": parent.id, "audit": None,
                         "status_on_approve": parent.status if parent.status in ("active", "needs_review", "draft") else "active",
                         "cause": {"event_ids": [], "belief_update_ids": [], "document": True},
                         "published_by": person(), "publish_note": note[:1000]})
        s.add(t)
        await s.flush()
        old = (await s.scalars(select(Pillar).where(Pillar.thesis_id == parent.id).order_by(Pillar.idx))).all()

        class P:  # the document's pillars, shaped for _pair
            def __init__(self, x):
                self.text, self.x = x["text"], x

        pairs, _, _ = _pair(old, [P(x) for x in d["pillars"]], lambda p: p.text)
        for i, x in enumerate(d["pillars"][:8]):
            match = next((o for o, n in pairs if n.x is x), None)
            p = clamp(float(x["p"])) if x.get("p") is not None and match is None else (match.p if match else 0.5)
            s.add(Pillar(thesis_id=t.id, idx=i, text=x["text"], p_prior=p, p=p,
                         entity_ids=match.entity_ids if match else [], metric_key=x.get("metric") or (match.metric_key if match else None)))
        olds = {f.description: f for f in (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == parent.id))).all()}
        for k in d["kills"]:
            prev = olds.get(k["description"])
            s.add(Falsifier(thesis_id=t.id, description=k["description"], entities=prev.entities if prev else [],
                            entity_ids=prev.entity_ids if prev else [], metric=k["metric"], comparator=k["comparator"],
                            threshold=k["threshold"], effect=k["effect"]))
        known = set((await s.scalars(select(Claim.id).where(Claim.id.in_(d["support"] | d["counter"] or {-1})))).all())
        d["support"], d["counter"] = d["support"] & known, d["counter"] & known   # a mistyped citation is dropped
        for cid in d["support"]:
            s.add(ThesisClaim(thesis_id=t.id, claim_id=cid, role="support", note="cited in the document"))
        for cid in d["counter"]:
            s.add(ThesisClaim(thesis_id=t.id, claim_id=cid, role="counter", note="cited as a risk in the document"))
        s.add(ThesisEvent(thesis_id=t.id, kind="revised", detail="published from the team document"))
        doc.published_version = t.id
        await s.commit()
        await s.refresh(t)
        return t

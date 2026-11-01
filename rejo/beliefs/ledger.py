"""Belief ledger: pillar backfill, time machine, drift detector, decisions, resolution + post-mortem, IC memo."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from rejo import llm
from rejo.auth import uid
from rejo.beliefs.update import clamp, logit, thesis_p
from rejo.db import (BeliefUpdate, Claim, Decision, Falsifier, Pillar, Resolution, Source, Thesis, ThesisClaim,
                     ThesisEvent, session)
from rejo.evidence.metrics import canonical
from rejo.evidence.score import similarity
from rejo.thesis.models import PillarSpec
from rejo.thesis.retrieve import entity_ids


class PillarSet(BaseModel):
    pillars: list[PillarSpec] = Field(description="2-5 sub-beliefs that must ALL hold for the thesis to be right")
    probability: float = Field(description="probability the thesis is right by the horizon, a decimal between 0 and 1 (e.g. 0.45)")
    horizon_months: int = Field(12, ge=1, le=60)


BACKFILL = """Turn an existing investment thesis into a calibrated bet: its probability of being right by the horizon, \
and 2-5 pillars (sub-beliefs that must all hold), each with a probability and, if possible, the metric that measures \
it. Base everything on the thesis text and its cited mechanism; respect the audit's concerns about overconfidence."""


async def ensure_pillars(thesis_id: int) -> bool:
    """Theses written before the belief ledger get pillars + p once (one reasoning call)."""
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        if t is None or (await s.scalar(select(func.count()).select_from(Pillar).where(Pillar.thesis_id == thesis_id))):
            return False
        d = (t.body or {}).get("draft") or {}
        audit = (t.body or {}).get("audit") or {}
        user = (f"Thesis: {t.claim}\nStance: {t.stance}\nConfidence after audit: {t.confidence}\n"
                f"Mechanism:\n" + "\n".join(f"- {m['text']}" for m in d.get("mechanism", [])) +
                f"\nRisks:\n" + "\n".join(f"- {r['text']}" for r in d.get("risks", [])) +
                f"\nAudit notes: {audit.get('notes', '')}")
    ps = await llm.structured(PillarSet, system=BACKFILL, user=user, tier="reason", effort="low", max_tokens=3000,
                              enforce_budget=False)
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        p0 = clamp(min(_prob(ps.probability), (t.confidence or _prob(ps.probability)) + 0.15))
        t.p, t.p_prior = p0, p0
        t.horizon = t.created_at.date() + timedelta(days=30 * ps.horizon_months)
        for i, pl in enumerate(ps.pillars[:5]):
            s.add(Pillar(thesis_id=t.id, idx=i, text=pl.text, p_prior=clamp(_prob(pl.p)), p=clamp(_prob(pl.p)),
                         entity_ids=await entity_ids(s, pl.entities), metric_key=canonical(pl.metric)[0] if pl.metric else None))
        await s.commit()
    return True


def _prob(x: float) -> float:
    """Models sometimes answer in percent (65) instead of a decimal (0.65)."""
    return x / 100 if x > 1 else x


async def timeline(thesis_id: int) -> dict:
    """The time machine: p and every pillar after each update, plus the evidence that moved it."""
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        pillars = (await s.scalars(select(Pillar).where(Pillar.thesis_id == thesis_id).order_by(Pillar.idx))).all()
        ups = (await s.execute(select(BeliefUpdate, Claim, Source).outerjoin(Claim, Claim.id == BeliefUpdate.claim_id)
                               .outerjoin(Source, Source.id == Claim.source_id)
                               .where(BeliefUpdate.thesis_id == thesis_id).order_by(BeliefUpdate.created_at, BeliefUpdate.id))).all()
    state = {pl.id: pl.p_prior for pl in pillars}
    # A replay thesis lives on evidence time: it starts at its cutoff and each update sits on its claim's date.
    replay = t.as_of is not None
    at0 = datetime.combine(t.as_of, time(12), tzinfo=timezone.utc) if replay else t.created_at
    if replay:
        ups = sorted(ups, key=lambda r: (r[1].as_of if r[1] else t.as_of, r[0].id))
    points = [{"at": at0, "p": t.p_prior, "pillars": dict(state), "update": None}]
    for u, c, src in ups:
        if u.pillar_id:
            state[u.pillar_id] = u.p_after
        at = datetime.combine(c.as_of, time(12), tzinfo=timezone.utc) if (replay and c and c.as_of) else u.created_at
        points.append({"at": max(at, at0), "p": u.thesis_p_after, "pillars": dict(state), "update": {
            "id": u.id, "pillar_id": u.pillar_id, "direction": u.direction, "log_lr": u.log_lr, "source": u.source,
            "rationale": u.rationale, "p_before": u.thesis_p_before, "p_after": u.thesis_p_after,
            "claim": {"id": c.id, "text": c.text, "as_of": c.as_of, "status": c.status, "source": src.name if src else None} if c else None}})
    return {"thesis_id": thesis_id, "p_prior": t.p_prior, "p": t.p, "horizon": t.horizon,
            "pillars": [{"id": pl.id, "idx": pl.idx, "text": pl.text, "p_prior": pl.p_prior, "p": pl.p,
                         "metric_key": pl.metric_key} for pl in pillars], "points": points}


async def drift(thesis_id: int) -> list[dict]:
    """Ways the reasoning can quietly go wrong, detected from the record (not from vibes)."""
    flags: list[dict] = []
    now = datetime.now(timezone.utc)
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        if t is None:
            return flags
        # 1. Goalposts moved: this version's pillars differ from v1's, but the stance is unchanged.
        if t.version > 1 and t.lineage_id:
            v1 = await s.scalar(select(Thesis).where(Thesis.lineage_id == t.lineage_id, Thesis.version == 1))
            if v1 and v1.stance == t.stance:
                p1 = (await s.scalars(select(Pillar.text).where(Pillar.thesis_id == v1.id))).all()
                pn = (await s.scalars(select(Pillar.text).where(Pillar.thesis_id == t.id))).all()
                kept = sum(1 for a in pn if any(similarity(a, b) >= 0.45 for b in p1))
                if p1 and pn and kept / max(len(pn), 1) < 0.5:
                    flags.append({"kind": "goalposts_moved", "severity": "high",
                                  "text": f"Same {t.stance} stance as v1, but {len(pn) - kept} of {len(pn)} pillars are new. "
                                          "Is this the same thesis, or a new one justifying the old position?"})
        # 2. Ignoring a kill fact.
        trig = (await s.execute(select(Falsifier, ThesisEvent).join(ThesisEvent, ThesisEvent.falsifier_id == Falsifier.id)
                                .where(Falsifier.thesis_id == thesis_id, Falsifier.status == "triggered"))).all()
        acted = await s.scalar(select(func.count()).select_from(Decision).where(Decision.thesis_id == thesis_id,
                                                                               Decision.user_id == uid()))
        for f, ev in trig:
            age = (now - ev.created_at).days
            if t.status in ("active", "needs_review") and age >= 3 and not acted:
                flags.append({"kind": "ignored_kill_fact", "severity": "high",
                              "text": f"Kill fact triggered {age} days ago (“{f.description}”) and nothing has been decided."})
        # 3. Confirmation bias: evidence against is accumulating but the belief isn't falling.
        since = now - timedelta(days=30)
        ups = (await s.scalars(select(BeliefUpdate).where(BeliefUpdate.thesis_id == thesis_id, BeliefUpdate.created_at >= since))).all()
        against = [u for u in ups if u.direction < 0]
        if len(ups) >= 4 and len(against) / len(ups) >= 0.5 and ups[-1].thesis_p_after >= ups[0].thesis_p_before - 0.01:
            flags.append({"kind": "confirmation_bias", "severity": "medium",
                          "text": f"{len(against)} of {len(ups)} updates in 30 days cut against the thesis, yet its probability has not fallen."})
        # 4. Overconfident relative to the evidence base.
        n_support = await s.scalar(select(func.count()).select_from(ThesisClaim).where(ThesisClaim.thesis_id == thesis_id, ThesisClaim.role == "support"))
        if (t.p or 0) >= 0.75 and (n_support or 0) < 4:
            flags.append({"kind": "thin_evidence", "severity": "medium",
                          "text": f"Probability {t.p:.0%} rests on only {n_support} supporting claims."})
        # 5. Horizon passed without resolution.
        if t.horizon and t.horizon < now.date() and not await s.get(Resolution, thesis_id):
            flags.append({"kind": "overdue", "severity": "medium", "text": f"Horizon {t.horizon} has passed: resolve it and score the call."})
    return flags


async def record_decision(thesis_id: int, action: str, ticker: str | None, side: str = "long", size_pct: float | None = None,
                          price: float | None = None, author: str = "me", note: str = "") -> Decision:
    from rejo.api.routers.prices import history

    if price is None and ticker:
        pts = await history(ticker, "1mo")
        price = pts[-1]["close"] if pts else None
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        d = Decision(thesis_id=thesis_id, action=action, ticker=(ticker or "").upper() or None, side=side, size_pct=size_pct,
                     price=price, p_at=t.p if t else None, author=author, note=note[:1000], user_id=uid())
        s.add(d)
        await s.commit()
        await s.refresh(d)
        return d


async def decisions_report(thesis_id: int) -> list[dict]:
    """Idea P&L per decision, and for every trim/close the sell counterfactual: what holding would have done."""
    from rejo.api.routers.prices import history

    async with session() as s:
        ds = (await s.scalars(select(Decision).where(Decision.thesis_id == thesis_id, Decision.user_id == uid())
                              .order_by(Decision.created_at))).all()
    out = []
    for d in ds:
        last = None
        if d.ticker:
            pts = await history(d.ticker, "1y")
            last = pts[-1]["close"] if pts else None
        move = (last / d.price - 1) if (last and d.price) else None
        signed = (move if d.side == "long" else -move) if move is not None else None
        row = {"id": d.id, "action": d.action, "ticker": d.ticker, "side": d.side, "size_pct": d.size_pct, "price": d.price,
               "p_at": d.p_at, "author": d.author, "note": d.note, "created_at": d.created_at, "price_now": last, "move": move}
        if d.action in ("open", "add"):
            row["pnl_since"] = signed
        elif d.action in ("trim", "close"):
            # Positive = selling was right (the position would have lost); negative = you sold a winner.
            row["sell_counterfactual"] = -signed if signed is not None else None
        out.append(row)
    return out


class Lessons(BaseModel):
    what_worked: list[str]
    what_failed: list[str]
    lesson: str = Field(description="one sentence the analyst should carry into the next thesis")


async def resolve(thesis_id: int, outcome: str, note: str = "", author: str | None = None, narrative: bool = True) -> dict:
    """Score the call (Brier), reconstruct what the evidence said and when, and write the post-mortem."""
    y = {"right": 1.0, "wrong": 0.0, "partial": 0.5}[outcome]
    tl = await timeline(thesis_id)
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == thesis_id))).all()
    p0, p1 = tl["p_prior"] or t.p or 0.5, t.p or 0.5
    ups = [pt["update"] for pt in tl["points"] if pt["update"]]
    toward = [u for u in ups if (u["p_after"] - u["p_before"]) * (1 if y >= 0.5 else -1) > 0]
    early = sorted(toward, key=lambda u: u["claim"]["as_of"] if u["claim"] else date.max)[:3]
    pm = {
        "brier_initial": round((p0 - y) ** 2, 4), "brier_final": round((p1 - y) ** 2, 4),
        "moved_right_way": (p1 - p0) * (y - 0.5) > 0,
        "pillars": [{"text": pl["text"], "p_prior": pl["p_prior"], "p": pl["p"]} for pl in tl["pillars"]],
        "earliest_correct_evidence": [{"claim_id": u["claim"]["id"], "text": u["claim"]["text"], "as_of": u["claim"]["as_of"]}
                                      for u in early if u["claim"]],
        "kill_facts": [{"description": f.description, "status": f.status} for f in fals],
        "decisions": await decisions_report(thesis_id),
    }
    if narrative and llm.available():
        try:
            les = await llm.structured(Lessons, tier="reason", effort="low", max_tokens=2000, enforce_budget=False,
                                       system="You write a short, honest investment post-mortem. Separate decision quality from outcome (avoid 'resulting').",
                                       user=f"Thesis: {t.claim}\nOutcome: {outcome}\nProbability at start {p0:.2f}, at end {p1:.2f}.\n"
                                            f"Record: {pm}")
            pm["lessons"] = les.model_dump()
        except llm.LLMError:
            pass
    import json

    pm = json.loads(json.dumps(pm, default=str))  # dates/datetimes -> ISO strings for JSONB
    async with session() as s:
        r = await s.get(Resolution, thesis_id)
        if r is None:
            r = Resolution(thesis_id=thesis_id, outcome=outcome, y=y)
            s.add(r)
        r.outcome, r.y, r.p_initial, r.p_final = outcome, y, p0, p1
        r.brier, r.postmortem, r.note, r.author = pm["brier_initial"], pm, note, author or t.author
        r.user_id = t.user_id
        th = await s.get(Thesis, thesis_id)
        th.status = "resolved"
        await s.commit()
    return {"thesis_id": thesis_id, "outcome": outcome, **pm}


async def calibration() -> dict:
    """Track record: Brier score and a reliability curve for every author, the AI included. Only theses with a defined
    outcome count: a probability with nothing concrete to resolve against cannot be calibrated."""
    from rejo.thesis.access import visible

    async with session() as s:
        rs = (await s.scalars(select(Resolution).join(Thesis, Thesis.id == Resolution.thesis_id)
                              .where(visible(), Thesis.outcome.is_not(None)))).all()
        undefined = await s.scalar(select(func.count()).select_from(Resolution).join(Thesis, Thesis.id == Resolution.thesis_id)
                                   .where(visible(), Thesis.outcome.is_(None)))
    by: dict[str, list[Resolution]] = {}
    for r in rs:
        by.setdefault(r.author, []).append(r)
    out = {}
    for author, xs in by.items():
        bins = []
        for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
            b = [r for r in xs if lo <= (r.p_initial or 0.5) < lo + 0.2 or (lo == 0.8 and (r.p_initial or 0) == 1)]
            if b:
                bins.append({"p_lo": lo, "p_hi": lo + 0.2, "n": len(b), "avg_p": round(sum(r.p_initial or 0.5 for r in b) / len(b), 3),
                             "hit_rate": round(sum(r.y for r in b) / len(b), 3)})
        out[author] = {"n": len(xs), "brier": round(sum(r.brier or 0 for r in xs) / len(xs), 4), "bins": bins}
    if undefined:
        out["_excluded_no_outcome"] = {"n": undefined}
    return out


async def memo(thesis_id: int) -> str:
    """One-page IC memo in Markdown: the bet, the pillars, variant view vs priced-in, kill facts — every line cited."""
    tl = await timeline(thesis_id)
    flags = await drift(thesis_id)
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        from rejo.db import Item

        cl = (await s.execute(select(ThesisClaim, Claim, Source, Item).join(Claim, Claim.id == ThesisClaim.claim_id)
                              .join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
                              .where(ThesisClaim.thesis_id == thesis_id))).all()
        fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == thesis_id))).all()
    from rejo.thesis.confidence import evidence_confidence

    conf = await evidence_confidence(thesis_id)
    d = (t.body or {}).get("draft") or {}
    pi = t.priced_in or {}
    check = {"primary": "primary record", "promoted": "verified at source", "blocked": "contradicted at source",
             "staged": "not yet verified at source"}
    ref = {c.id: (f"[C{c.id}] {src.name} ({src.tier or 'U'}, {c.as_of}, {check.get(c.gate or '', c.status or 'unchecked')}"
                  f"{', ' + c.verdict.lower().replace('_', ' ') if c.verdict else ''}) — “{(c.quote or '')[:300]}”"
                  + (f" <{it.url}>" if it.url else "")) for _, c, src, it in cl}
    kind = "probability of the outcome" if t.outcome else "research assessment (no defined outcome, uncalibrated)"
    L = [f"# {t.title}", "", f"**The bet:** {t.claim}", "",
         f"**Outcome:** {t.outcome or 'not defined'}", "",
         f"**{(t.p or 0):.0%}** {kind} (started at {(t.p_prior or 0):.0%}) · stance **{t.stance}** · horizon {t.horizon} · v{t.version}", "",
         f"**Evidence confidence:** {conf['label']} ({conf['score']:.2f}) — {conf['parts'].get('n_support', 0)} supporting claims, "
         f"{conf['parts'].get('origins', 0)} independent origins, {conf['parts'].get('quality', 0):.0%} primary or verified at source", "",
         "## Pillars — all must hold", ""]
    L += [f"{i + 1}. {pl['text']} — **{pl['p']:.0%}** (from {pl['p_prior']:.0%})" for i, pl in enumerate(tl["pillars"])]
    L += ["", "## Why (mechanism)", ""]
    L += [f"- {m['text']} " + " ".join(f"[C{i}]" for i in m.get("claim_ids", [])) for m in d.get("mechanism", [])]
    L += ["", "## Variant view vs what's priced in", "", pi.get("model_view") or "—", ""]
    if pi.get("price_moves"):
        L.append("Price moves (30d): " + ", ".join(f"{k} {v:+.1%}" for k, v in pi["price_moves"].items()))
    if pi.get("markets"):
        L += [f"- Market: {m['text']}" for m in pi["markets"][:4]]
    L += ["", "## Kill facts — what would prove us wrong", ""]
    L += [f"- [{f.status}] {f.description}" + (f" ({f.metric} {f.comparator} {f.threshold})" if f.metric else "") for f in fals]
    L += ["", "## Risks", ""] + [f"- {r['text']} " + " ".join(f"[C{i}]" for i in r.get("claim_ids", [])) for r in d.get("risks", [])]
    if flags:
        L += ["", "## Process flags", ""] + [f"- **{f['kind'].replace('_', ' ')}**: {f['text']}" for f in flags]
    L += ["", "## Receipts", ""] + [f"- {v}" for v in ref.values()]
    L += ["", f"_Generated by rejo on {datetime.now(timezone.utc).date()} · every [C#] resolves to a verbatim quote in its source._"]
    return "\n".join(L)

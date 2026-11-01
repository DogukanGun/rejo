"""The tick: revise theses the evidence has outrun, then write new ones for ready topics, within a daily cap."""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, select

from rejo import events, llm
from rejo.autothesis import question, readiness
from rejo.config import settings
from rejo.db import (AutoCandidate, Claim, Decision, Falsifier, Pillar, Thesis, ThesisEvent, session)

log = logging.getLogger("rejo.autothesis")
AUTHOR = "rejo-auto"
EST_COST = 0.10          # headroom per build (plan + draft + audit is ~$0.07)
REVISE_NEW_CLAIMS = 15
REVISE_DP = 0.15
REVISE_KILL_DAYS = 3


def _midnight() -> datetime:
    return datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)


async def used_today() -> dict:
    """Auto-theses written today (successes count against the cap; attempts are capped at twice that)."""
    async with session() as s:
        rows = (await s.execute(select(Thesis.status).where(Thesis.author == AUTHOR, Thesis.created_at >= _midnight()))).all()
    return {"built": sum(1 for (st,) in rows if st != "failed"), "attempts": len(rows)}


async def _can_spend() -> bool:
    return await llm.spent_today("llm") + EST_COST < settings().llm_daily_budget_usd


async def revise_due() -> list[tuple[int, str]]:
    """Live forward-looking theses the evidence has outrun: (thesis_id, why)."""
    out = []
    now = datetime.now(timezone.utc)
    async with session() as s:
        live = (await s.scalars(select(Thesis).where(Thesis.superseded_by.is_(None), Thesis.as_of.is_(None),
                                                     Thesis.status.in_(["active", "needs_review"])))).all()
        for t in live:
            if (t.body or {}).get("auto", {}).get("dismissed"):
                continue
            ents = set()
            for ids in (await s.scalars(select(Pillar.entity_ids).where(Pillar.thesis_id == t.id))).all():
                ents |= set(ids or [])
            for ids in (await s.scalars(select(Falsifier.entity_ids).where(Falsifier.thesis_id == t.id))).all():
                ents |= set(ids or [])
            fresh = 0
            if ents:
                fresh = await s.scalar(select(func.count()).select_from(Claim).where(
                    Claim.created_at > t.created_at, Claim.decision.in_(["act", "investigate"]),
                    Claim.status.is_distinct_from("unverified"), Claim.entity_ids.overlap(sorted(ents)))) or 0
            if t.p is not None and t.p_prior is not None and abs(t.p - t.p_prior) >= REVISE_DP:
                out.append((t.id, f"probability moved {t.p_prior:.0%} → {t.p:.0%} since this version"))
                continue
            trig = await s.scalar(select(func.min(ThesisEvent.created_at)).join(Falsifier, Falsifier.id == ThesisEvent.falsifier_id)
                                  .where(Falsifier.thesis_id == t.id, Falsifier.status == "triggered"))
            acted = await s.scalar(select(func.count()).select_from(Decision).where(Decision.thesis_id == t.id,
                                                                                  Decision.created_at >= t.created_at))
            if trig and now - trig > timedelta(days=REVISE_KILL_DAYS) and not acted:
                out.append((t.id, f"a kill fact triggered {(now - trig).days} days ago and nothing changed"))
            elif fresh >= REVISE_NEW_CLAIMS:
                out.append((t.id, f"{fresh} new act/investigate claims on its entities since it was written"))
    return out


async def tick(max_new: int | None = None) -> dict:
    s_ = settings()
    res: dict = {"enabled": s_.auto_thesis_enabled, "revised": [], "built": [], "skipped": [], "stopped": None}
    if not s_.auto_thesis_enabled or not llm.available():
        res["stopped"] = "disabled" if not s_.auto_thesis_enabled else "no LLM key"
        return res
    from rejo.thesis import build

    used = await used_today()
    quota = min(s_.auto_thesis_per_day - used["built"], 2 * s_.auto_thesis_per_day - used["attempts"])
    if max_new is not None:
        quota = min(quota, max_new)
    res["quota"] = quota
    ts = await readiness.refresh()
    if quota <= 0:
        res["stopped"] = "daily cap reached"
        return res

    # 1. Revisions first (at most 2 a day of the quota): existing beliefs the evidence has outrun.
    for tid, why in (await revise_due())[:min(2, quota)]:
        if not await _can_spend():
            res["stopped"] = "LLM budget"
            return res
        try:
            t = await build.revise(tid, extra=f"Why rejo is revising now: {why}", author=AUTHOR,
                                   auto={"revision_of": tid, "why_now": why}, enforce_budget=True)
        except llm.BudgetExceeded:
            res["stopped"] = "LLM budget"
            return res
        res["revised"].append({"from": tid, "to": t.id, "why": why})
        await events.publish("thesis.auto", thesis_id=t.id, action="revised", title=t.title, why=why)
        quota -= 1

    # 2. New theses for ready topics; one per entity per tick.
    async with session() as s:
        cands = {c.topic_key: c for c in (await s.scalars(select(AutoCandidate).where(AutoCandidate.state == "ready"))).all()}
    seen: set[int] = set()
    for tp in await _fair_order([t for t in ts if t.state == "ready" and t.key in cands]):
        if quota <= 0:
            break
        if seen & set(tp.entity_ids):
            continue
        if not await _can_spend():
            res["stopped"] = "LLM budget"
            break
        cand = cands[tp.key]
        try:
            q = await question.write(tp)
        except llm.LLMError as exc:
            res["stopped"] = f"question writer: {exc}"
            break
        seen |= set(tp.entity_ids)
        dup = await question.duplicate_of(q.question, tp.entity_ids) if q.worth_writing else None
        if not q.worth_writing or dup:
            why = f"duplicate of thesis #{dup}" if dup else f"declined: {q.why_now or 'evidence is not bet-worthy (announcements, chatter)'}"
            await _mark(cand.id, "skipped", why)
            res["skipped"].append({"topic": tp.label, "why": why})
            continue
        auto = {"candidate_id": cand.id, "topic": tp.label, "topic_key": tp.key, "why_now": q.why_now, "stats": tp.stats}
        try:
            t = await build.build(q.question, extra_context=f"Why now: {q.why_now}\nEvidence base: {tp.reason}",
                                  author=AUTHOR, auto=auto, enforce_budget=True)
        except llm.BudgetExceeded:
            res["stopped"] = "LLM budget"
            break
        if no_bet(t):
            async with session() as s:
                th = await s.get(Thesis, t.id)
                th.status = "failed"
                th.body = {**th.body, "error": "auto: the draft declined to bet (thin support, or neutral at low confidence)"}
                await s.commit()
            await _mark(cand.id, "skipped", "draft declined to bet (thin support or neutral, low confidence)", t.id)
            res["skipped"].append({"topic": tp.label, "why": "draft declined to bet", "thesis_id": t.id})
            continue
        await _mark(cand.id, "built", q.why_now, t.id)
        res["built"].append({"thesis_id": t.id, "topic": tp.label, "title": t.title, "p": t.p})
        await events.publish("thesis.auto", thesis_id=t.id, action="new", title=t.title, why=q.why_now)
        quota -= 1
    log.info("autothesis tick: %s", res)
    return res


async def _fair_order(topics: list) -> list:
    """Topics in the workspace lens first; within each group, round-robin across industries so one busy industry
    (the AI stack, historically) cannot take the whole daily quota."""
    from sqlalchemy import text as _t

    from rejo.api.lens import current

    ids = sorted({e for t in topics for e in t.entity_ids})
    async with session() as s:
        lens = await current(s)
        ind = dict((await s.execute(_t("SELECT id, industry FROM entities WHERE id = ANY(:i)"), {"i": ids})).all()) if ids else {}

    def group(ts: list) -> list:
        by: dict[str, list] = {}
        for t in ts:  # topics arrive best-first; keep that order inside each industry
            by.setdefault(next((ind[e] for e in t.entity_ids if ind.get(e)), "other"), []).append(t)
        out, lanes = [], list(by.values())
        while any(lanes):
            for lane in lanes:
                if lane:
                    out.append(lane.pop(0))
        return out

    inside = [t for t in topics if lens.any(t.entity_ids)]
    return group(inside) + (group([t for t in topics if t not in inside]) if not lens.all else [])


def no_bet(t: Thesis) -> bool:
    """The draft itself declined to bet: failed, under two supporting claims, or neutral at low confidence."""
    d = (t.body or {}).get("draft") or {}
    return (t.status == "failed" or len(d.get("supporting", [])) < 2
            or (d.get("stance") == "neutral" and (d.get("confidence") or 0) <= 0.35))


async def _mark(cid: int, state: str, reason: str, thesis_id: int | None = None) -> None:
    async with session() as s:
        c = await s.get(AutoCandidate, cid)
        c.state, c.reason, c.built_at = state, reason[:500], datetime.now(timezone.utc)
        if thesis_id:
            c.thesis_id = thesis_id
        await s.commit()


async def keep(thesis_id: int) -> None:
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        t.body = {**t.body, "auto": {**(t.body.get("auto") or {}), "kept": True}}
        await s.commit()


async def dismiss(thesis_id: int, mute_days: int = 30) -> None:
    """Retire an auto-thesis and mute its topic so it is not rewritten next tick."""
    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        auto = t.body.get("auto") or {}
        t.status = "killed"
        t.body = {**t.body, "auto": {**auto, "dismissed": True}}
        s.add(ThesisEvent(thesis_id=t.id, kind="killed", detail="dismissed from the auto inbox"))
        key = auto.get("topic_key")
        if key and (c := await s.scalar(select(AutoCandidate).where(AutoCandidate.topic_key == key))):
            c.state, c.reason = "dismissed", "dismissed by you"
            c.muted_until = datetime.now(timezone.utc) + timedelta(days=mute_days)
        await s.commit()

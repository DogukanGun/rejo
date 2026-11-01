"""Blind replay for a track record now: write theses as of past dates from only the evidence that existed then,
replay everything that arrived since through the belief ledger, and score them provisionally.

Provisional, never Brier: a 12-month thesis written last week cannot be resolved yet. What can be scored is
whether the later evidence moved the belief toward the stance, whether price agreed, and which kill facts fired."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from rejo import llm
from rejo.autothesis import question, readiness
from rejo.config import settings
from rejo.db import Claim, Entity, Falsifier, Thesis, ThesisEvent, session

log = logging.getLogger("rejo.autothesis.backfill")
AUTHOR = "rejo-backfill"


async def replay(thesis_id: int, max_judge: int = 40) -> dict:
    """Push every claim dated after the cutoff through the pillars (in date order) and the metric falsifiers."""
    from rejo.beliefs.update import apply, apply_kill_fact
    from rejo.thesis.monitor import metric_hit

    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        later = (await s.scalars(select(Claim.id).where(Claim.as_of > t.as_of, Claim.superseded_by.is_(None))
                                 .order_by(Claim.as_of, Claim.id))).all()
        fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == thesis_id, Falsifier.status == "open"))).all()
        cs = (await s.scalars(select(Claim).where(Claim.id.in_(later), Claim.metric.is_not(None)))).all() if fals else []
    b = await apply(list(later), thesis_ids=[thesis_id], max_judge=max_judge, source="replay")
    kills = []
    for f in fals:
        hit = next((c for c in cs if metric_hit(c, f)), None)
        if hit is None:
            continue
        async with session() as s:
            ff = await s.get(Falsifier, f.id)
            if f.effect == "kill_risk":
                ff.status = "triggered"
            s.add(ThesisEvent(thesis_id=thesis_id, kind=f.effect, falsifier_id=f.id, claim_id=hit.id,
                              match="metric", detail=f"replay: {hit.text[:200]}"))
            await s.commit()
        await apply_kill_fact(thesis_id, hit.id, f.effect, f"replay: {f.description}")
        kills.append({"falsifier": f.description, "effect": f.effect, "claim_id": hit.id, "as_of": str(hit.as_of)})
    return {"later_claims": len(later), "updates": b["updates"], "candidates": b["candidates"], "kill_facts": kills}


async def score(thesis_id: int, kill_facts: list[dict] | None = None) -> dict:
    """Provisional score: did later evidence and price move with the thesis?"""
    from rejo.api.routers.prices import change, history

    async with session() as s:
        t = await s.get(Thesis, thesis_id)
        eids = set()
        for f in (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == thesis_id))).all():
            eids |= set(f.entity_ids or [])
        tickers = (await s.scalars(select(Entity.ticker).where(Entity.id.in_(eids), Entity.ticker.is_not(None)))).all()
    prices = []
    for tk in sorted(set(tickers))[:4]:
        mv = change(await history(tk, "6mo"), since=t.as_of)
        if mv is not None:
            prices.append({"ticker": tk, "move": mv})
    dp = round((t.p or 0) - (t.p_prior or 0), 4)
    sign = {"long": 1, "short": -1}.get(t.stance or "", 0)
    avg = sum(p["move"] for p in prices) / len(prices) if prices else None
    out = {"cutoff": str(t.as_of), "p_then": t.p_prior, "p_now": t.p, "dp": dp,
           "evidence_hit": (dp > 0.005) if abs(dp) > 0.005 else None,
           "price": prices, "price_move": round(avg, 4) if avg is not None else None,
           "price_hit": (avg * sign > 0) if (avg is not None and sign) else None, "kill_facts": kill_facts or [],
           "scored_at": datetime.now(timezone.utc).isoformat()}
    async with session() as s:
        th = await s.get(Thesis, thesis_id)
        th.body = {**th.body, "provisional": out}
        await s.commit()
    return out


async def run(n: int = 10, cutoffs_days: tuple[int, ...] = (8, 6), max_judge: int = 40) -> list[dict]:
    from rejo.thesis import build

    today = datetime.now(timezone.utc).date()
    per = max(1, -(-n // len(cutoffs_days)))
    out: list[dict] = []
    seen: set[int] = set()
    for d in cutoffs_days:
        cutoff: date = today - timedelta(days=d)
        ready = [t for t in await readiness.topics(as_of=cutoff) if t.state == "ready"]
        made = 0
        for tp in ready:
            if made >= per or len(out) >= n:
                break
            if seen & set(tp.entity_ids):
                continue
            if await llm.spent_today("llm") + 0.12 >= settings().llm_daily_budget_usd:
                log.warning("backfill stopped: LLM budget")
                return out
            try:
                q = await question.write(tp, as_of=cutoff)
                if not q.worth_writing or await question.duplicate_of(q.question, tp.entity_ids, as_of=cutoff):
                    continue
                seen |= set(tp.entity_ids)
                t = await build.build(q.question, as_of=cutoff, author=AUTHOR, enforce_budget=True,
                                      extra_context=f"Why now: {q.why_now}",
                                      auto={"backfill": True, "cutoff": str(cutoff), "topic": tp.label,
                                            "topic_key": tp.key, "why_now": q.why_now, "stats": tp.stats})
            except llm.BudgetExceeded:
                log.warning("backfill stopped: LLM budget")
                return out
            from rejo.autothesis.run import no_bet

            if no_bet(t):
                async with session() as s:
                    th = await s.get(Thesis, t.id)
                    th.status, th.body = "failed", {**th.body, "error": "backfill: the draft declined to bet"}
                    await s.commit()
                continue
            r = await replay(t.id, max_judge=max_judge)
            sc = await score(t.id, r["kill_facts"])
            out.append({"thesis_id": t.id, "cutoff": str(cutoff), "topic": tp.label, "title": t.title, **r, "provisional": sc})
            log.info("backfill #%s %s: p %s -> %s, %s kill facts", t.id, t.title, sc["p_then"], sc["p_now"], len(r["kill_facts"]))
            made += 1
    return out


async def provisional() -> dict:
    """The provisional track record across replayed theses."""
    async with session() as s:
        ts = (await s.scalars(select(Thesis).where(Thesis.author == AUTHOR, Thesis.status != "failed"))).all()
    rows = [{"thesis_id": t.id, "title": t.title, "stance": t.stance, **t.body["provisional"]} for t in ts if (t.body or {}).get("provisional")]
    ev = [r["evidence_hit"] for r in rows if r["evidence_hit"] is not None]
    px = [r["price_hit"] for r in rows if r["price_hit"] is not None]
    return {"n": len(rows), "evidence_hit_rate": round(sum(ev) / len(ev), 2) if ev else None, "n_evidence": len(ev),
            "price_hit_rate": round(sum(px) / len(px), 2) if px else None, "n_price": len(px),
            "kill_facts": sum(len(r.get("kill_facts") or []) for r in rows), "items": rows}

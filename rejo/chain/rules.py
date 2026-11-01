"""Strategies: a rule on one asset plus kill facts. Evaluation only ever PROPOSES an intent; the user approves and signs.
  dca           buy amount_usd every `every_hours`, unless a kill fact fired
  dip_buy       buy amount_usd when the price is `dip_pct`% under its 20-day average, unless a kill fact fired
  thesis_guard  hold; when a kill fact fires, propose selling amount_usd
Kill facts: {"metric": price|price_change_7d|vs_avg_20d|tvl|tvl_change_7d|fees_7d, "node": id, "op": "<"|">",
"value": number, "label": text}. Each check is stored with its number and source."""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.chain import market, trade
from rejo.db import ChainIntent, ChainNode, ChainStrategy, session

log = logging.getLogger(__name__)
RULES = {"dca": "Buy on a schedule", "dip_buy": "Buy the dip", "thesis_guard": "Exit when the thesis breaks"}
METRICS = {"price": "price ($)", "price_change_7d": "7-day price change (%)", "vs_avg_20d": "price vs 20-day average (%)",
           "tvl": "TVL ($)", "tvl_change_7d": "7-day TVL change (%)", "fees_7d": "fees, last 7 days ($)"}


async def thesis_kill_facts(s: AsyncSession, thesis_id: int) -> list[dict]:
    """The linked thesis's kill facts, as strategy checks: fired when triggered or when an unreviewed kill-risk event
    hit it. A thesis that was revised is followed to its live version."""
    from rejo.db import Falsifier, Thesis, ThesisEvent

    t = await s.get(Thesis, thesis_id)
    while t is not None and t.superseded_by:
        t = await s.get(Thesis, t.superseded_by)
    if t is None:
        return []
    hit = set((await s.scalars(select(ThesisEvent.falsifier_id).where(
        ThesisEvent.thesis_id == t.id, ThesisEvent.kind == "kill_risk", ThesisEvent.reviewed.is_(False)))).all())
    out = []
    for f in (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == t.id, Falsifier.status != "retired"))).all():
        if f.effect not in (None, "kill_risk"):
            continue
        rule = f" ({f.metric} {f.comparator} {f.threshold:g})" if f.metric and f.comparator and f.threshold is not None else ""
        out.append({"metric": f.metric, "label": f"Thesis: {f.description}{rule}", "current": None,
                    "fired": f.status == "triggered" or f.id in hit, "source": f"/theses/{t.id}?tab=events", "thesis": t.id})
    return out


async def check_kill_facts(s: AsyncSession, st: ChainStrategy) -> list[dict]:
    out = await thesis_kill_facts(s, st.thesis_id) if st.thesis_id else []
    for kf in st.kill_facts or []:
        node = await s.get(ChainNode, kf.get("node") or st.node_id)
        value, src = (await market.metric(kf["metric"], node)) if node and kf.get("metric") in METRICS else (None, "")
        fired = value is not None and (value < kf["value"] if kf.get("op") == "<" else value > kf["value"])
        out.append({**kf, "current": value, "fired": fired, "source": src})
    return out


async def decide(s: AsyncSession, st: ChainStrategy) -> dict:
    kills = await check_kill_facts(s, st)
    fired = [k for k in kills if k["fired"]]
    p = st.params or {}
    amt = float(p.get("amount_usd") or 10)
    last = await s.scalar(select(ChainIntent).where(ChainIntent.strategy_id == st.id, ChainIntent.status != "cancelled")
                          .order_by(ChainIntent.created_at.desc()).limit(1))
    node = await s.get(ChainNode, st.node_id)
    base = {"kill_facts": kills, "action": "hold", "amount_usd": amt}

    def since(hours: float) -> bool:
        return last is None or trade.now() - last.created_at >= timedelta(hours=hours)

    if st.rule == "thesis_guard":
        if fired and since(float(p.get("cooldown_hours") or 24)):
            return base | {"action": "sell", "reason": "Kill fact fired: " + "; ".join(k.get("label") or k["metric"] for k in fired)}
        return base | {"reason": "Thesis intact" if not fired else "Kill fact fired; exit already proposed"}
    if fired:
        return base | {"reason": "Paused: " + "; ".join(k.get("label") or k["metric"] for k in fired)}
    if st.rule == "dca":
        every = float(p.get("every_hours") or 24)
        return base | ({"action": "buy", "reason": f"Scheduled buy (every {every:g}h)"} if since(every)
                       else {"reason": f"Next buy after {every:g}h"})
    if st.rule == "dip_buy":
        dip = float(p.get("dip_pct") or 8)
        vs, src = await market.metric("vs_avg_20d", node)
        base["signal"] = {"vs_avg_20d": vs, "source": src}
        if vs is not None and vs <= -dip and since(float(p.get("cooldown_hours") or 24)):
            return base | {"action": "buy", "reason": f"{node.symbol} is {vs:.1f}% under its 20-day average (trigger {dip:g}%)"}
        return base | {"reason": f"{node.symbol} vs 20-day average: {vs:.1f}%" if vs is not None else "No price history"}
    return base | {"reason": f"Unknown rule {st.rule}"}


async def evaluate(s: AsyncSession, st: ChainStrategy) -> tuple[dict, ChainIntent | None]:
    d = await decide(s, st)
    st.last_eval_at, st.last_check = trade.now(), {k: v for k, v in d.items()}
    it = None
    if d["action"] != "hold" and st.active:
        open_ = await s.scalar(select(ChainIntent.id).where(ChainIntent.strategy_id == st.id, ChainIntent.status == "proposed"))
        if not open_:
            node = await s.get(ChainNode, st.node_id)
            try:
                it = await trade.propose(s, user_id=st.user_id, node=node, side=d["action"], amount_usd=d["amount_usd"],
                                         wallet=st.wallet, reason=d["reason"], strategy_id=st.id, confidential=st.confidential)
            except trade.TradeError as exc:
                st.last_check = st.last_check | {"blocked": str(exc)}
    return d, it


async def run_all() -> dict:
    """Worker job: evaluate active strategies, then refresh intents still in flight."""
    from rejo.chain import aurora

    n = proposed = refreshed = 0
    async with session() as s:
        for st in (await s.scalars(select(ChainStrategy).where(ChainStrategy.active.is_(True)))).all():
            try:
                _, it = await evaluate(s, st)
                n += 1
                proposed += bool(it)
            except Exception as exc:   # one bad data source must not stop the others
                log.warning("strategy %s: %s", st.id, exc)
        for it in (await s.scalars(select(ChainIntent).where(ChainIntent.status.in_(trade.OPEN[1:])))).all():
            try:
                await trade.refresh(it)
                refreshed += 1
            except aurora.AuroraError as exc:
                it.error = str(exc)[:500]
        await s.commit()
    return {"evaluated": n, "proposed": proposed, "refreshed": refreshed}

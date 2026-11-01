"""Is it already priced? Three code-computed signals, no model call:

  markets    prediction-market claims (Polymarket/Kalshi) on the thesis entities
  coverage   how many distinct sources discussed the entities in the last 14 days
             (broad coverage = consensus; a thesis everyone is writing is less of an edge)
  price      30-day return of the public tickers among the entities (yfinance; best effort)
  expectations  what the sell side expects now: consensus growth, estimate revisions, targets, valuation
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import Claim, Entity, Item

log = logging.getLogger(__name__)


async def priced_in(s: AsyncSession, ents: list[int], as_of: date | None) -> dict:
    if not ents:
        return {"markets": [], "coverage_sources_14d": 0, "price_moves": {}}
    cutoff = as_of or date.today()
    markets = (await s.execute(
        select(Claim.text, Claim.value, Claim.as_of).join(Item, Item.id == Claim.item_id)
        .where(Item.kind == "market", Claim.entity_ids.overlap(ents), Claim.as_of <= cutoff)
        .order_by(Claim.as_of.desc()).limit(10))).all()
    coverage = await s.scalar(
        select(func.count(func.distinct(Claim.source_id))).where(
            Claim.entity_ids.overlap(ents), Claim.as_of <= cutoff, Claim.as_of >= cutoff - timedelta(days=14)))
    tickers = [t for t in (await s.scalars(select(Entity.ticker).where(Entity.id.in_(ents), Entity.ticker.is_not(None)))).all()]
    moves = await asyncio.to_thread(_price_moves, tickers[:8], cutoff) if tickers else {}
    from rejo.chain.market import coin_change

    for name, meta in (await s.execute(select(Entity.name, Entity.meta).where(
            Entity.id.in_(ents), Entity.industry == "blockchain", Entity.ticker.is_(None)))).all()[:8]:
        if (meta or {}).get("coin_id"):   # blockchain assets: the 30-day move from DefiLlama prices
            _, since, _ = await coin_change(meta["coin_id"], cutoff - timedelta(days=30))
            if since is not None:
                moves[name] = round(since, 4)
    return {"markets": [{"text": t, "prob": v, "as_of": str(d)} for t, v, d in markets],
            "coverage_sources_14d": coverage or 0, "price_moves": moves,
            "expectations": await expectations(s, tickers[:8], cutoff)}


async def expectations(s: AsyncSession, tickers: list[str], cutoff: date) -> dict[str, dict]:
    from sqlalchemy import text

    out = {}
    for tk in tickers:
        r = (await s.execute(text("SELECT day, data FROM market_snapshots WHERE ticker = :t AND day <= :d ORDER BY day DESC LIMIT 1"),
                             {"t": tk, "d": cutoff})).first()
        if not r:
            continue
        d = r[1]
        q, y = (d.get("consensus") or {}).get("0q") or {}, (d.get("consensus") or {}).get("0y") or {}
        out[tk] = {"day": str(r[0]), "cons_revenue_q": q.get("revenue_avg"), "cons_growth_q": q.get("revenue_growth"),
                   "cons_growth_y": y.get("revenue_growth"), "eps_rev_30d": y.get("eps_rev_30d"), "eps_rev_90d": y.get("eps_rev_90d"),
                   "target_upside": d.get("target_upside"), "pe_forward": d.get("pe_forward"), "ev_sales": d.get("ev_sales"),
                   "recs": d.get("recs"), "next_earnings": d.get("next_earnings"), "currency": d.get("fin_currency")}
    return out


def _price_moves(tickers: list[str], cutoff: date) -> dict[str, float]:
    try:
        import yfinance as yf
    except ImportError:
        return {}
    out = {}
    try:
        data = yf.download(tickers, start=cutoff - timedelta(days=45), end=cutoff + timedelta(days=1),
                           progress=False, auto_adjust=True)["Close"]
        for t in tickers:
            # Recent yfinance keeps a ticker column level even for one ticker.
            col = data[t] if hasattr(data, "columns") and t in data.columns else data
            if hasattr(col, "columns"):
                col = col.iloc[:, 0]
            col = col.dropna()
            if len(col) >= 2:
                window = col[col.index >= str(cutoff - timedelta(days=30))]
                if len(window) >= 2:
                    out[t] = round(float(window.iloc[-1] / window.iloc[0] - 1), 4)
    except Exception as exc:  # unofficial API: never fail a thesis on it
        log.info("price moves unavailable: %s", exc)
    return out

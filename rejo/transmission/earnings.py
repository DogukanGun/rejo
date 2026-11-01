"""Earnings-date history per ticker (yfinance), with the first trading day the market can react."""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import EarningsHistory, Entity, session

log = logging.getLogger("rejo.transmission")


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def reaction_day(at: datetime) -> date:
    """After the US close (>= 16:00 local) or on a weekend -> next weekday; otherwise the same day."""
    d = at.date()
    if at.timetz().replace(tzinfo=None) >= time(16, 0):
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _fetch(ticker: str) -> list[dict]:
    import yfinance as yf

    try:
        df = yf.Ticker(ticker).get_earnings_dates(limit=28)
    except Exception as exc:
        log.info("earnings dates %s: %s", ticker, exc)
        return []
    if df is None:
        return []
    out, seen = [], set()
    for at, r in df.iterrows():
        at = at.to_pydatetime()
        if at in seen:  # the source sometimes lists one print twice
            continue
        seen.add(at)
        out.append({"ticker": ticker, "at": at, "reaction_day": reaction_day(at), "eps_est": _num(r.get("EPS Estimate")),
                    "eps_actual": _num(r.get("Reported EPS")), "surprise": _num(r.get("Surprise(%)"))})
    return out


async def refresh(concurrency: int = 6) -> dict:
    async with session() as s:
        tks = sorted((await s.scalars(select(Entity.ticker).where(Entity.in_universe.is_(True), Entity.ticker.is_not(None)))).all())
    sem = asyncio.Semaphore(concurrency)
    n = 0

    async def one(tk: str) -> None:
        nonlocal n
        async with sem:
            rows = await asyncio.to_thread(_fetch, tk)
        if not rows:
            return
        async with session() as s:
            st = insert(EarningsHistory).values(rows)
            await s.execute(st.on_conflict_do_update(index_elements=["ticker", "at"], set_={
                "eps_est": st.excluded.eps_est, "eps_actual": st.excluded.eps_actual, "surprise": st.excluded.surprise}))
            await s.commit()
        n += len(rows)

    await asyncio.gather(*(one(t) for t in tks))
    return {"tickers": len(tks), "rows": n}

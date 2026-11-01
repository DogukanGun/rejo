"""Daily closes for the whole universe in a few batched downloads (yfinance), upserted into price_daily."""

from __future__ import annotations

import asyncio
import logging
import math

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Entity, PriceDaily, session

log = logging.getLogger("rejo.prices")


def _download(tickers: list[str], period: str) -> list[dict]:
    import yfinance as yf

    df = yf.download(tickers, period=period, interval="1d", group_by="ticker", auto_adjust=True, progress=False, threads=True)
    rows = []
    for tk in tickers:
        try:
            sub = df[tk] if len(tickers) > 1 else df
        except KeyError:
            continue
        for day, r in sub.iterrows():
            c = r.get("Close")
            if c is None or (isinstance(c, float) and math.isnan(c)):
                continue
            v = r.get("Volume")
            rows.append({"ticker": tk, "day": day.date(), "close": float(c),
                         "volume": None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)})
    return rows


async def refresh(period: str = "5d", chunk: int = 120) -> dict:
    """period: '1y' for the first load, '5d' for daily updates."""
    async with session() as s:
        tickers = sorted((await s.scalars(select(Entity.ticker).where(Entity.in_universe.is_(True), Entity.ticker.is_not(None)))).all())
    n = 0
    for i in range(0, len(tickers), chunk):
        rows = await asyncio.to_thread(_download, tickers[i:i + chunk], period)
        async with session() as s:
            for j in range(0, len(rows), 2000):
                part = rows[j:j + 2000]
                st = insert(PriceDaily).values(part)
                await s.execute(st.on_conflict_do_update(index_elements=["ticker", "day"],
                                                         set_={"close": st.excluded.close, "volume": st.excluded.volume}))
            await s.commit()
        n += len(rows)
    log.info("prices: %s rows for %s tickers", n, len(tickers))
    return {"tickers": len(tickers), "rows": n}

"""Daily price history for a ticker (yfinance; unofficial, best effort, cached 1h)."""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from rejo.api.routers.common import TTLCache

router = APIRouter()
log = logging.getLogger(__name__)
_cache = TTLCache(3600)
RANGES = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd"}


def _history(ticker: str, rng: str) -> list[dict]:
    import yfinance as yf

    df = yf.Ticker(ticker).history(period=rng, interval="1d", auto_adjust=True)
    return [{"date": idx.date().isoformat(), "close": round(float(r["Close"]), 4), "volume": int(r.get("Volume") or 0)}
            for idx, r in df.iterrows() if r["Close"] == r["Close"]]


async def history(ticker: str, rng: str = "6mo") -> list[dict]:
    key = (ticker.upper(), rng)
    if (hit := _cache.get(key)) is not None:
        return hit
    try:
        pts = await asyncio.wait_for(asyncio.to_thread(_history, ticker.upper(), rng), timeout=25)
    except Exception as exc:
        log.info("price history %s failed: %s", ticker, exc)
        pts = []
    return _cache.put(key, pts)


def change(pts: list[dict], days: int | None = None, since: date | None = None) -> float | None:
    if len(pts) < 2:
        return None
    last = pts[-1]["close"]
    if since is not None:
        base = next((p["close"] for p in pts if p["date"] >= since.isoformat()), None)
    else:
        base = pts[-1 - min(days or 1, len(pts) - 1)]["close"]
    return round(last / base - 1, 4) if base else None


@router.get("/prices/{ticker}")
async def prices(ticker: str, range: str = Query("6mo")):
    if range not in RANGES:
        raise HTTPException(400, f"range must be one of {sorted(RANGES)}")
    pts = await history(ticker, range)
    ytd = await history(ticker, "ytd") if range != "ytd" else pts
    return {"ticker": ticker.upper(), "range": range, "points": pts, "last": pts[-1]["close"] if pts else None,
            "change_1d": change(pts, 1), "change_30d": change(pts, 21), "change_ytd": change(ytd, len(ytd) - 1) if ytd else None}

"""Abnormal returns: a stock's daily return minus its sector's (market-cap weighted, built from our own universe).

Loaded once into memory as numpy arrays (607 tickers x ~1,260 days fits easily)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
from sqlalchemy import text

from rejo.db import session


@dataclass
class Panel:
    days: list[date]
    tickers: list[str]
    ret: np.ndarray        # days x tickers, simple returns (nan where missing)
    abn: np.ndarray        # days x tickers, return minus sector return
    tix: dict[str, int]
    dix: dict[date, int]
    d64: np.ndarray = None   # days as datetime64, for fast lookups
    cum: np.ndarray = None   # cumulative abnormal return (nan treated as 0), for O(1) windows
    nan_cum: np.ndarray = None

    def __post_init__(self):
        self.d64 = np.array(self.days, dtype="datetime64[D]")
        a = np.nan_to_num(self.abn, nan=0.0)
        self.cum = np.vstack([np.zeros((1, a.shape[1])), np.cumsum(a, axis=0)])
        self.nan_cum = np.vstack([np.zeros((1, a.shape[1])), np.cumsum(np.isnan(self.abn), axis=0)])

    def window(self, ticker: str, start: date, n: int) -> float | None:
        """Cumulative abnormal return over n trading days starting at the first trading day >= start."""
        j = self.tix.get(ticker)
        i = self.dix.get(start)
        if i is None:
            i = self.first_on_or_after(start)
        if j is None or i is None or i + n > len(self.days):
            return None
        if self.nan_cum[i + n, j] - self.nan_cum[i, j] > max(1, n // 4):
            return None
        return float(self.cum[i + n, j] - self.cum[i, j])

    def between(self, ticker: str, start: date, end: date) -> float | None:
        j, i0, i1 = self.tix.get(ticker), self.first_on_or_after(start), self.last_on_or_before(end)
        if j is None or i0 is None or i1 is None or i1 < i0:
            return None
        return float(self.cum[i1 + 1, j] - self.cum[i0, j])

    def first_on_or_after(self, d: date) -> int | None:
        i = int(np.searchsorted(self.d64, np.datetime64(d)))
        return i if i < len(self.days) else None

    def last_on_or_before(self, d: date) -> int | None:
        i = int(np.searchsorted(self.d64, np.datetime64(d), side="right")) - 1
        return i if i >= 0 else None

    def vol(self, ticker: str, end: date, n: int = 60) -> float | None:
        j, i = self.tix.get(ticker), self.last_on_or_before(end)
        if j is None or i is None or i < 20:
            return None
        seg = self.abn[max(0, i - n):i, j]
        seg = seg[~np.isnan(seg)]
        return float(seg.std()) if len(seg) > 15 else None

    def beta(self, a: str, b: str, end: date, n: int = 60) -> float | None:
        """Beta of a's returns on b's over n days ending at `end` (hedge ratio)."""
        ja, jb, i = self.tix.get(a), self.tix.get(b), self.last_on_or_before(end)
        if ja is None or jb is None or i is None or i < 20:
            return None
        x, y = self.ret[max(0, i - n):i, jb], self.ret[max(0, i - n):i, ja]
        m = ~(np.isnan(x) | np.isnan(y))
        if m.sum() < 20 or x[m].var() == 0:
            return None
        return float(np.cov(y[m], x[m])[0, 1] / x[m].var())


_panel: Panel | None = None


async def load(force: bool = False) -> Panel:
    global _panel
    if _panel is not None and not force:
        return _panel
    async with session() as s:
        rows = (await s.execute(text("""SELECT p.ticker, p.day, p.close, coalesce(e.sector, 'Other') sector, coalesce(e.market_cap, 1e9) mc
            FROM price_daily p JOIN entities e ON e.ticker = p.ticker WHERE e.in_universe ORDER BY p.day"""))).all()
    days = sorted({r[1] for r in rows})
    tickers = sorted({r[0] for r in rows})
    dix, tix = {d: i for i, d in enumerate(days)}, {t: j for j, t in enumerate(tickers)}
    px = np.full((len(days), len(tickers)), np.nan)
    sector, mcap = {}, {}
    for tk, d, c, sec, mc in rows:
        px[dix[d], tix[tk]] = c
        sector[tk], mcap[tk] = sec, mc
    # forward-fill single gaps so a missing day does not create a fake return
    for j in range(px.shape[1]):
        col = px[:, j]
        for i in range(1, len(col)):
            if np.isnan(col[i]) and not np.isnan(col[i - 1]) and i + 1 < len(col) and not np.isnan(col[i + 1]):
                col[i] = col[i - 1]
    ret = np.full_like(px, np.nan)
    ret[1:] = px[1:] / px[:-1] - 1
    ret[np.abs(ret) > 0.6] = np.nan   # splits / bad prints
    abn = np.full_like(ret, np.nan)
    for sec in set(sector.values()):
        cols = [tix[t] for t in tickers if sector[t] == sec]
        w = np.array([mcap[tickers[c]] for c in cols], dtype=float)
        r = ret[:, cols]
        m = ~np.isnan(r)
        idx = np.nansum(np.where(m, r * w, 0), axis=1) / np.maximum(np.where(m, w, 0).sum(axis=1), 1)
        abn[:, cols] = r - idx[:, None]
    _panel = Panel(days, tickers, ret, abn, tix, dix)
    return _panel

"""Chain-implied revenue: what a company's suppliers, customers and peers say about its next quarter.

For each (target, driver) pair, the change in the target's year-on-year revenue growth is regressed on the change in
the driver's year-on-year growth `lag` calendar quarters earlier (lag 0-2) and on the target's own last growth
(mean reversion); see `fit`. The model nests the naive forecast, so a driver only moves the number when its history
says it should.

Honesty rules, enforced here in code:
- Point-in-time: a driver reading is only usable for target quarter q if it was *filed before the target filed q*
  (backtest) or before the as-of day (live). A model is fit only on target quarters filed before the one predicted.
- The lag is chosen inside each fold by in-sample fit, never by test error.
- Walk-forward: every test quarter is predicted from a model that never saw it. A driver is kept only if its
  out-of-sample error beats the naive forecast (growth = last quarter's growth) on the same quarters.
- The ensemble weights each kept driver by 1/error^2, using only errors from earlier test quarters.
Pure numpy; no LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

LAGS = (0, 1, 2)
MIN_TRAIN = 8
MAX_TEST = 12
MIN_TEST = 4
CLIP = (-0.9, 6.0)
BAND = 1.25  # interval half-width, in units of the ensemble's backtest error
EDGE = 0.95  # a driver is kept only if its error is at least 5% below naive


def cal_quarter(period_end: date) -> str:
    """Calendar quarter a fiscal quarter mostly falls in (fiscal quarters ending in early months shift back)."""
    d = period_end - timedelta(days=45)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def quarter_end(q: str) -> date:
    y, k = int(q[:4]), int(q[5])
    return date(y + (k == 4), (k * 3) % 12 + 1, 1) - timedelta(days=1)


def qshift(q: str, n: int) -> str:
    y, k = int(q[:4]), int(q[5]) - 1
    t = y * 4 + k + n
    return f"{t // 4}Q{t % 4 + 1}"


def yoy(levels: dict[str, tuple[float, date]]) -> dict[str, tuple[float, date]]:
    """Year-on-year growth per calendar quarter, known once both quarters are filed."""
    out = {}
    for q, (v, filed) in levels.items():
        prev = levels.get(qshift(q, -4))
        if prev and prev[0] and prev[0] > 0 and v is not None:
            g = float(np.clip(v / prev[0] - 1, *CLIP))
            out[q] = (g, max(filed, prev[1]))
    return out


def _ols(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """(a, b, r2) for y = a + b x."""
    xm, ym = x.mean(), y.mean()
    vx = ((x - xm) ** 2).sum()
    b = float(((x - xm) * (y - ym)).sum() / vx) if vx > 1e-12 else 0.0
    a = float(ym - b * xm)
    ss = ((y - ym) ** 2).sum()
    r2 = float(1 - ((y - a - b * x) ** 2).sum() / ss) if ss > 1e-12 else 0.0
    return a, b, r2


@dataclass
class Fit:
    lag: int
    a: float
    b: float
    r2: float
    n: int
    c: float = 0.0   # mean reversion of the target's own growth


def fit(y: dict[str, tuple[float, date]], x: dict[str, tuple[float, date]], target_q: str, cutoff: date) -> tuple[Fit, float] | None:
    """Acceleration model with mean reversion, which nests the naive forecast (all coefficients 0):
        g[q] - g[q-1] = a + b * (x[q-lag] - x[q-lag-1]) + c * g[q-1]
    The target's growth changes when its driver's growth changed (b), and unusual growth fades (c < 0: one-offs such
    as an acquisition or a commodity spike do not persist forever). Coefficients are shrunk toward 0 by n/(n+4), so a
    weak link barely moves the forecast. Fit on target quarters filed before `cutoff`; the lag is chosen by in-sample
    R^2 among lags whose driver readings for `target_q` were public before `cutoff`.
    Returns the fit and the predicted growth for `target_q`."""
    prev = y.get(qshift(target_q, -1))
    if not prev or prev[1] >= cutoff:
        return None
    best: tuple[Fit, float] | None = None
    for lag in LAGS:
        x1, x0 = x.get(qshift(target_q, -lag)), x.get(qshift(target_q, -lag - 1))
        if not x1 or not x0 or x1[1] >= cutoff:
            continue
        rows, ys = [], []
        for q, (g, f) in y.items():
            p_, a1, a0 = y.get(qshift(q, -1)), x.get(qshift(q, -lag)), x.get(qshift(q, -lag - 1))
            if f < cutoff and q < target_q and p_ and a1 and a0 and a1[1] < cutoff:
                rows.append((1.0, a1[0] - a0[0], p_[0]))
                ys.append(g - p_[0])
        n = len(rows)
        if n < MIN_TRAIN:
            continue
        X, Y = np.array(rows), np.array(ys)
        coef = np.linalg.lstsq(X, Y, rcond=None)[0] * n / (n + 4)
        ss = float(((Y - Y.mean()) ** 2).sum())
        r2 = 1 - float(((Y - X @ coef) ** 2).sum()) / ss if ss > 1e-12 else 0.0
        f = Fit(lag, float(coef[0]), float(coef[1]), r2, n)
        f.c = float(coef[2])
        g_hat = prev[0] + coef[0] + coef[1] * (x1[0] - x0[0]) + coef[2] * prev[0]
        if best is None or r2 > best[0].r2:
            best = (f, float(np.clip(g_hat, *CLIP)))
    return best


@dataclass
class DriverResult:
    key: str
    errors: dict[str, float] = field(default_factory=dict)      # test quarter -> |error|
    naive: dict[str, float] = field(default_factory=dict)
    lags: list[int] = field(default_factory=list)

    @property
    def mae(self) -> float | None:
        return float(np.mean(list(self.errors.values()))) if self.errors else None

    @property
    def naive_mae(self) -> float | None:
        return float(np.mean([self.naive[q] for q in self.errors])) if self.errors else None

    @property
    def kept(self) -> bool:
        return len(self.errors) >= MIN_TEST and self.mae is not None and self.mae < EDGE * (self.naive_mae or 0)


def backtest(key: str, y: dict[str, tuple[float, date]], x: dict[str, tuple[float, date]]) -> tuple[DriverResult, dict[str, float]]:
    """Walk-forward over the target's last MAX_TEST quarters. Returns errors and the out-of-sample predictions."""
    res, preds = DriverResult(key), {}
    qs = sorted(y)
    for t in qs[-MAX_TEST:]:
        g, filed = y[t]
        prev = y.get(qshift(t, -1))
        if not prev:
            continue
        got = fit(y, x, t, filed)
        if not got:
            continue
        f, gh = got
        res.errors[t] = abs(gh - g)
        res.naive[t] = abs(prev[0] - g)
        res.lags.append(f.lag)
        preds[t] = gh
    return res, preds


def ensemble_backtest(y: dict[str, tuple[float, date]], drivers: dict[str, tuple[DriverResult, dict[str, float]]]) -> dict:
    """Out-of-sample error of the combined forecast, weighting each driver by errors from earlier quarters only."""
    errs, naive = [], []
    for t in sorted(y)[-MAX_TEST:]:
        prev = y.get(qshift(t, -1))
        num = den = 0.0
        for res, preds in drivers.values():
            if t not in preds:
                continue
            past = [e for q, e in res.errors.items() if q < t]
            w = 1 / max(np.mean(past), 0.01) ** 2 if len(past) >= 2 else 1.0
            num += w * preds[t]
            den += w
        if den and prev:
            errs.append(abs(num / den - y[t][0]))
            naive.append(abs(prev[0] - y[t][0]))
    if not errs:
        return {"n": 0}
    return {"n": len(errs), "mae": float(np.mean(errs)), "naive_mae": float(np.mean(naive)),
            "beats_naive": float(np.mean([e < n for e, n in zip(errs, naive)]))}


def combine(preds: list[tuple[float, float]]) -> tuple[float, float]:
    """(growth, error) from (prediction, backtest mae) pairs: 1/mae^2 weights; error = weighted mean mae (conservative)."""
    w = np.array([1 / max(m, 0.01) ** 2 for _, m in preds])
    g = float((w * np.array([p for p, _ in preds])).sum() / w.sum())
    e = float((w * np.array([m for _, m in preds])).sum() / w.sum())
    return g, e

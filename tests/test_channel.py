"""Channel checks: the model recovers a real lead, never uses readings that were not public yet, drops noise drivers."""

from datetime import date, timedelta

import numpy as np

from rejo.channel import model


def _quarters(n: int, start: str = "2016Q1") -> list[str]:
    return [model.qshift(start, i) for i in range(n)]


def _end(q: str) -> date:
    y, k = int(q[:4]), int(q[5])
    return date(y, k * 3, 28)


def _series(growth: list[float], qs: list[str], filed_after: int = 30) -> dict[str, tuple[float, date]]:
    return {q: (g, _end(q) + timedelta(days=filed_after)) for q, g in zip(qs, growth)}


def _world(seed=0, n=40, lag=1, b=0.8, noise=0.01):
    rng = np.random.default_rng(seed)
    qs = _quarters(n)
    x = np.cumsum(rng.normal(0, 0.06, n)) + 0.1
    y = np.zeros(n)
    y[: lag + 2] = 0.1
    for t in range(lag + 2, n):
        y[t] = y[t - 1] + b * (x[t - lag] - x[t - lag - 1]) + rng.normal(0, noise)
    return qs, x, y


def test_recovers_lead_and_beats_naive():
    qs, x, y = _world()
    ys, xs = _series(list(y), qs, 40), _series(list(x), qs, 20)   # driver reports before the target
    res, _ = model.backtest("drv", ys, xs)
    assert res.kept and res.mae < 0.5 * res.naive_mae
    assert max(set(res.lags), key=res.lags.count) == 1
    f, g = model.fit(ys, xs, model.qshift(qs[-1], 1), _end(qs[-1]) + timedelta(days=60))
    assert f.lag == 1 and 0.6 < f.b < 0.85


def test_never_uses_readings_published_after_the_target():
    qs, x, y = _world()
    ys = _series(list(y), qs, 30)
    late = _series(list(x), qs, 125)   # each driver quarter comes out after the target's next quarter
    res, _ = model.backtest("drv", ys, {q: v for q, v in late.items()})
    # with lag 0 or 1 the driver reading is never public in time; only lag 2 readings can be used
    assert all(lag == 2 for lag in res.lags)


def test_noise_driver_is_dropped():
    qs, _, y = _world(seed=1)
    noise = np.random.default_rng(7).normal(0.1, 0.2, len(qs))
    res, _ = model.backtest("noise", _series(list(y), qs, 40), _series(list(noise), qs, 20))
    assert not res.kept


def test_yoy_and_calendar_quarters():
    assert model.cal_quarter(date(2026, 7, 26)) == "2026Q2"      # NVIDIA's fiscal Q2 sits in calendar Q2
    assert model.cal_quarter(date(2026, 3, 31)) == "2026Q1"
    lv = {"2025Q1": (100.0, date(2025, 5, 1)), "2026Q1": (130.0, date(2026, 5, 1))}
    g, filed = model.yoy(lv)["2026Q1"]
    assert abs(g - 0.3) < 1e-9 and filed == date(2026, 5, 1)


def test_combine_weights_better_drivers_more():
    g, e = model.combine([(0.10, 0.05), (0.30, 0.20)])
    assert 0.10 < g < 0.12 and 0.05 <= e < 0.1

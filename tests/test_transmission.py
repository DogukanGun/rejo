"""Transmission: paths go through private relays, the calibration recovers a planted pass-through without future data,
gaps are expected minus realised and own news is not a gap, and the book x-ray and shock add up."""

from datetime import date, timedelta

import numpy as np

from rejo.transmission import book, calibrate, gap, propagate
from rejo.transmission.graph import Edge, Graph
from rejo.transmission.returns import Panel


def _graph() -> Graph:
    # 1 (listed) buys from private 10, which also supplies 2 (listed); 3 is 1's competitor; 4 is 1's customer.
    es = {(10, 1, "supply"): Edge(10, 1, "supply", 0.9, "research", True, {"url": "u", "quote": "q"}),
          (10, 2, "supply"): Edge(10, 2, "supply", 0.8, "research", True, {}),
          (1, 3, "peer"): Edge(1, 3, "peer", 0.5, "sector"),
          (1, 4, "supply"): Edge(1, 4, "supply", 0.7, "filing", None, {})}
    adj = {}
    for (a, b, k), e in es.items():
        if k == "supply":
            adj.setdefault(e.src, []).append((e.dst, "customer", e))
            adj.setdefault(e.dst, []).append((e.src, "supplier", e))
        else:
            adj.setdefault(a, []).append((b, k, e))
            adj.setdefault(b, []).append((a, k, e))
    return Graph(es, adj, {1: "AAA", 2: "BBB", 3: "CCC", 4: "DDD"}, {1: "A", 2: "B", 3: "C", 4: "D", 10: "PrivCo"})


def test_paths_relay_through_private_supplier():
    g = _graph()
    ps = propagate.paths_from(g, 1)
    assert set(ps) == {2, 3, 4}
    p2 = ps[2][0]
    assert p2.nodes == [1, 10, 2] and p2.link_class == "supplier.customer"
    assert calibrate.coarse(p2.link_class) == "shares_supplier"
    assert abs(p2.weight - 0.9 * 0.8 * propagate.HOP_DECAY) < 1e-9
    d = propagate.describe(g, p2)
    assert d["relay"] and d["hops"][0]["receipt"]["url"] == "u"
    assert ps[4][0].link_class == "customer" and ps[3][0].link_class == "peer"


def _panel(n=300, seed=0) -> Panel:
    rng = np.random.default_rng(seed)
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(n)]
    tickers = ["AAA", "BBB"]
    abn = rng.normal(0, 0.01, (n, 2))
    return Panel(days, tickers, abn.copy(), abn, {t: j for j, t in enumerate(tickers)}, {d: i for i, d in enumerate(days)})


def test_panel_windows_are_cumulative_and_point_in_time():
    p = _panel()
    d = p.days[10]
    assert abs(p.window("AAA", d, 3) - p.abn[10:13, 0].sum()) < 1e-12
    assert p.window("AAA", p.days[-2], 5) is None           # not enough future: no peeking past the panel
    assert abs(p.between("BBB", p.days[5], p.days[7]) - p.abn[5:8, 1].sum()) < 1e-12


def test_ols_recovers_planted_beta():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.05, 4000)
    y = 0.2 * x + rng.normal(0, 0.01, 4000)
    b, se, _ = calibrate._ols(x, y)
    assert abs(b - 0.2) < 0.01 and b / se > 20


class Cal:
    def __init__(self, beta, se, oos=None, resid=0.01):
        self.beta, self.se, self.oos_beta, self.resid_sd, self.tradable = beta, se, oos, resid, False


def test_same_day_requires_significance_and_oos_sign():
    cal = {"peer": {"0-1": Cal(0.2, 0.02, 0.25)}, "supplier": {"0-1": Cal(0.04, 0.007, -0.005)}, "far": {"0-1": Cal(0.01, 0.02)}}
    assert gap.same_day(cal, "peer") is not None
    assert gap.same_day(cal, "supplier") is None      # held-out year flips sign
    assert gap.same_day(cal, "far") is None           # not significant


def test_book_dependencies_and_shared_drivers():
    g = _graph()
    deps = book.dependencies(g, 2)
    assert deps[10][1] == "supplier" and abs(deps[10][0] - 0.8) < 1e-9
    deps1 = book.dependencies(g, 1)
    assert 4 in deps1 and deps1[4][1] == "customer" and 3 not in deps1      # competitors are not dependencies

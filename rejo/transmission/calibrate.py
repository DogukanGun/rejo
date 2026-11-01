"""How much of a company's earnings-day move reaches the companies linked to it, and when.

Event study over five years of earnings prints: for every print at source S with a two-day abnormal move m, and every
listed company T linked within three hops with exposure x, regress T's abnormal return over each window on x*m:

    window '0-1'     reaction days 0..1      (priced immediately)
    window '2-10'    trading days 2..10      (drift: the market was slow)
    window '11-40'   trading days 11..40     (late drift)
    window 'to_report' from day 2 up to the day before T's own next print (if within 60 days; Madsen 2017)

by link class. A class is 'tradable' only if its drift (2-10 or 11-40) is significant in-sample (|t| >= 2) and has the
same sign with |t| >= 1.5 on the held-out last 12 months. Targets reporting within 3 days of the source are dropped
(their own print would contaminate the window).

Caveat, stated in the UI: links come from today's graph (filings, research, seed); a backtest using them over five
years assumes the relationships existed then. Supply relationships are sticky, but this is a known look-ahead."""

from __future__ import annotations

import bisect
import logging
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import TransmissionCalibration, session
from rejo.transmission import propagate
from rejo.transmission.graph import Graph, load as load_graph
from rejo.transmission.returns import Panel, load as load_panel

log = logging.getLogger("rejo.transmission")
WINDOWS = {"0-1": (0, 2), "2-10": (2, 9), "11-40": (11, 30)}
OOS_DAYS = 365


def coarse(cls: str) -> str:
    """Collapse path classes into the ones with enough observations to measure."""
    parts = cls.split(".")
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return {"supplier.supplier": "supplier.supplier", "customer.customer": "customer.customer",
                "supplier.customer": "shares_supplier", "customer.supplier": "shares_customer"}.get(cls, "peer2")
    return "far"


def _ols(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Slope through the origin with a heteroskedasticity-robust standard error; residual sd."""
    sxx = float((x * x).sum())
    if sxx <= 0 or len(x) < 30:
        return 0.0, float("inf"), 0.0
    b = float((x * y).sum() / sxx)
    r = y - b * x
    se = float(np.sqrt((x * x * r * r).sum()) / sxx)
    return b, se, float(r.std())


async def observations(g: Graph | None = None, p: Panel | None = None, since: date | None = None) -> dict[str, list]:
    """(class, window) -> list of (x, y, event_day). Built from earnings prints with a measurable move."""
    g = g or await load_graph()
    p = p or await load_panel()
    since = since or p.days[0] + timedelta(days=60)
    async with session() as s:
        prints = (await s.execute(text("""SELECT h.ticker, h.reaction_day, e.id FROM earnings_history h JOIN entities e ON e.ticker = h.ticker
            WHERE h.eps_actual IS NOT NULL AND h.reaction_day >= :d ORDER BY h.reaction_day"""), {"d": since})).all()
    report_days: dict[str, list[date]] = defaultdict(list)
    busy: set[tuple[str, date]] = set()   # (ticker, day) within 3 days of that ticker's own print
    for tk, d, _ in prints:
        report_days[tk].append(d)
        for k in range(-3, 4):
            busy.add((tk, d + timedelta(days=k)))
    tick_of = g.listed
    cache: dict[int, dict] = {}
    obs: dict[tuple[str, str], list] = defaultdict(list)
    for tk, day, eid in prints:
        m = p.window(tk, day, 2)
        if m is None or abs(m) < 0.005:
            continue
        if eid not in cache:
            cache[eid] = {t: (propagate.exposure(ps), coarse(ps[0].link_class)) for t, ps in propagate.paths_from(g, eid).items()}
        i0 = p.first_on_or_after(day)
        if i0 is None:
            continue
        for t, (x, cls) in cache[eid].items():
            ttk = tick_of.get(t)
            if not ttk or ttk == tk:
                continue
            if (ttk, day) in busy:
                continue
            own = report_days.get(ttk, [])
            for w, (a, n) in WINDOWS.items():
                if i0 + a + n > len(p.days):
                    continue
                y = p.window(ttk, p.days[i0 + a], n)
                if y is not None:
                    obs[(cls, w)].append((x * m, y, day))
            k = bisect.bisect_right(own, day + timedelta(days=3))
            nxt = own[k] if k < len(own) else None
            if nxt and (nxt - day).days <= 60 and i0 + 2 < len(p.days):
                y = p.between(ttk, p.days[i0 + 2], nxt - timedelta(days=1))
                if y is not None:
                    obs[(cls, "to_report")].append((x * m, y, day))
    return obs


async def fit(store: bool = True) -> list[dict]:
    p = await load_panel()
    obs = await observations(p=p)
    cut = p.days[-1] - timedelta(days=OOS_DAYS)
    rows = []
    for (cls, w), data in obs.items():
        a = np.array([(x, y) for x, y, d in data if d < cut])
        b = np.array([(x, y) for x, y, d in data if d >= cut])
        if len(a) < 30:
            continue
        beta, se, rsd = _ols(a[:, 0], a[:, 1])
        ob, ose, _ = _ols(b[:, 0], b[:, 1]) if len(b) >= 30 else (None, None, None)
        rows.append({"link_class": cls, "window": w, "beta": beta, "se": se, "n": len(a), "resid_sd": rsd,
                     "oos_beta": ob, "oos_se": ose, "oos_n": len(b)})
    by_cls = defaultdict(dict)
    for r in rows:
        by_cls[r["link_class"]][r["window"]] = r
    for cls, ws in by_cls.items():
        drift = [ws[w] for w in ("2-10", "11-40") if w in ws]
        ok = any(abs(r["beta"] / r["se"]) >= 2 and r["oos_beta"] is not None and r["oos_se"]
                 and np.sign(r["oos_beta"]) == np.sign(r["beta"]) and abs(r["oos_beta"] / r["oos_se"]) >= 1.5 for r in drift)
        for r in ws.values():
            r["tradable"] = bool(ok)
    if store:
        async with session() as s:
            for r in rows:
                st = insert(TransmissionCalibration).values(**r)
                await s.execute(st.on_conflict_do_update(constraint="uq_transmission_calibration",
                                                         set_={k: st.excluded[k] for k in r if k not in ("link_class", "window")} | {"fitted_at": text("now()")}))
            await s.commit()
    return sorted(rows, key=lambda r: (r["link_class"], r["window"]))

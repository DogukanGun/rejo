"""For every recent event: which listed companies it reaches, what each should move by on the event days (the calibrated
same-day pass-through, the effect that holds out of sample), what each has moved so far, the gap, the consensus
revision since, the next report, and a hedge. Gaps are 'open' while the reaction window is live; afterwards the outcome
is recorded (did the name catch up in the following weeks?) so a drift call can earn its place in the track record."""

from __future__ import annotations

import logging
from datetime import date, timedelta

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import TransmissionCalibration, TransmissionEvent, TransmissionImpact, session
from rejo.transmission import propagate
from rejo.transmission.calibrate import coarse
from rejo.transmission.graph import Graph
from rejo.transmission.returns import Panel

log = logging.getLogger("rejo.transmission")
MIN_T = 2.0          # a link class transmits on the event days only if its same-day beta has |t| >= 2 (in- and out-of-sample sign agree)
MAX_TARGETS = 60
WINDOW_DAYS = 2


async def coefficients() -> dict[str, dict]:
    async with session() as s:
        rows = (await s.scalars(select(TransmissionCalibration))).all()
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r.link_class, {})[r.window] = r
    return out


def same_day(cal: dict, cls: str):
    r = (cal.get(cls) or {}).get("0-1")
    if not r or not r.se or abs(r.beta / r.se) < MIN_T:
        return None
    if r.oos_beta is not None and np.sign(r.oos_beta) != np.sign(r.beta):
        return None
    return r


async def _consensus_rev(s, ticker: str, since: date) -> float | None:
    rows = (await s.execute(text("""SELECT day, (data->'consensus'->'0y'->>'eps_avg')::float FROM market_snapshots
        WHERE ticker = :t AND data->'consensus'->'0y'->>'eps_avg' IS NOT NULL ORDER BY day"""), {"t": ticker})).all()
    before = [v for d, v in rows if d <= since]
    after = [v for d, v in rows if d > since]
    if not before or not after or not before[-1]:
        return None
    return after[-1] / before[-1] - 1


def hedge(p: Panel, g: Graph, target: int, source: int, impacted: dict[int, float], today: date, sub: dict[int, str]) -> dict | None:
    """Pair the target against the most correlated same-sub-industry name that is least exposed to this event."""
    t = g.listed.get(target)
    best = None
    for other, tk in g.listed.items():
        if other in (target, source) or sub.get(other) != sub.get(target) or abs(impacted.get(other, 0)) > 0.25:
            continue
        b = p.beta(t, tk, today)
        if b is None or b <= 0:
            continue
        if best is None or b > best[1]:
            best = (other, b, tk)
    if not best:
        return None
    return {"entity_id": best[0], "ticker": best[2], "name": g.names.get(best[0]), "ratio": round(best[1], 2),
            "why": "same sub-industry, least exposed to this event: isolates the read-across from the sector"}


async def compute(p: Panel, g: Graph, today: date | None = None, lookback: int = 45) -> dict:
    today = today or p.days[-1]
    cal = await coefficients()
    stats = {"events": 0, "impacts": 0, "open": 0}
    async with session() as s:
        evs = (await s.scalars(select(TransmissionEvent).where(TransmissionEvent.day >= today - timedelta(days=lookback)))).all()
        nxt = dict((await s.execute(text("""SELECT DISTINCT ON (e.id) e.id, (m.data->>'next_earnings')::date FROM entities e
            JOIN market_snapshots m ON m.ticker = e.ticker WHERE e.in_universe ORDER BY e.id, m.day DESC"""))).all())
        sub = dict((await s.execute(text("SELECT id, sub_industry FROM entities WHERE in_universe"))).all())
        for ev in evs:
            stats["events"] += 1
            src_tk = g.listed.get(ev.entity_id)
            ps = propagate.paths_from(g, ev.entity_id)
            scored = []
            for t, paths in ps.items():
                cls = coarse(paths[0].link_class)
                r = same_day(cal, cls)
                if r is None:
                    continue
                x = propagate.exposure(paths)
                scored.append((t, paths, cls, r, x, r.beta * x * ev.shock))
            scored.sort(key=lambda z: -abs(z[5]))
            impacted = {t: z for t, *_, z in scored}
            i0 = p.first_on_or_after(ev.day)
            for t, paths, cls, r, x, expected in scored[:MAX_TARGETS]:
                tk = g.listed[t]
                if ev.kind == "upcoming":
                    realized, gap, gz, status = None, None, None, "scenario"
                else:
                    n_avail = 0 if i0 is None else min(WINDOW_DAYS, len(p.days) - i0)
                    realized = p.window(tk, ev.day, n_avail) if n_avail else 0.0
                    if realized is None:
                        continue
                    gap = expected - realized
                    sd = (r.resid_sd or 0.02) * max(1.0, abs(ev.shock) / 0.05)
                    gz = gap / sd if sd else None
                    live = i0 is None or len(p.days) - i0 <= WINDOW_DAYS or ev.kind == "claim"
                    priced = np.sign(realized) == np.sign(expected) and abs(realized) >= 0.7 * abs(expected)
                    tv = p.vol(tk, ev.day) or 0.02
                    # Moved hard the other way, or far beyond the link's share: that is the target's own news, not a gap.
                    own_news = abs(realized) > max(2.5 * abs(expected), 2 * tv) and np.sign(realized) != np.sign(expected)
                    status = ("priced" if priced else "own_news" if own_news
                              else "open" if live and abs(expected) >= 0.004 else "expired")
                h = hedge(p, g, t, ev.entity_id, impacted, today, sub) if status in ("open", "scenario") and abs(expected) >= 0.005 else None
                drift = (cal.get(cls) or {}).get("2-10")
                values = {"event_id": ev.id, "target_id": t, "exposure": round(x, 3), "hops": len(paths[0].nodes) - 1, "link_class": cls,
                          "paths": [propagate.describe(g, q) for q in paths[:3]], "expected": expected,
                          "expected_drift": (drift.beta * x * ev.shock) if drift and drift.tradable else None,
                          "realized": realized, "gap": gap, "gap_z": gz,
                          "consensus_rev": await _consensus_rev(s, tk, ev.day) if ev.kind != "upcoming" else None,
                          "next_report": nxt.get(t), "window_end": ev.day + timedelta(days=14), "hedge": h, "status": status}
                st = insert(TransmissionImpact).values(**values)
                await s.execute(st.on_conflict_do_update(constraint="uq_transmission_impact",
                                                         set_={k: st.excluded[k] for k in values if k not in ("event_id", "target_id")} | {"updated_at": text("now()")}))
                stats["impacts"] += 1
                stats["open"] += status == "open"
        await s.commit()
    return stats


async def outcomes(p: Panel) -> int:
    """For gaps whose window has passed: did the name catch up over the next 2-30 trading days? (the live track record)"""
    n = 0
    async with session() as s:
        rows = (await s.execute(select(TransmissionImpact, TransmissionEvent).join(TransmissionEvent, TransmissionEvent.id == TransmissionImpact.event_id)
                                .where(TransmissionImpact.outcome.is_(None), TransmissionImpact.status.in_(["open", "expired"]),
                                       TransmissionEvent.kind.in_(["earnings", "move"])))).all()
        tick = dict((await s.execute(text("SELECT id, ticker FROM entities WHERE ticker IS NOT NULL"))).all())
        for imp, ev in rows:
            i0 = p.first_on_or_after(ev.day)
            if i0 is None or i0 + 12 > len(p.days) or imp.gap is None:
                continue
            tk = tick.get(imp.target_id)
            later = p.window(tk, p.days[i0 + WINDOW_DAYS], 10)
            if later is None:
                continue
            imp.outcome = {"drift_2_11": later, "caught_up": bool(np.sign(later) == np.sign(imp.gap) and abs(imp.gap) > 0.002),
                           "captured": later * float(np.sign(imp.gap)), "measured_on": str(p.days[-1])}
            imp.status = "closed"
            n += 1
        await s.commit()
    return n


async def track_record() -> dict:
    async with session() as s:
        r = (await s.execute(text("""SELECT count(*), avg((outcome->>'caught_up')::boolean::int), avg((outcome->>'captured')::float)
            FROM transmission_impacts WHERE outcome IS NOT NULL AND abs(coalesce(gap_z, 0)) >= 1"""))).first()
    return {"n": r[0], "hit_rate": r[1], "avg_captured": r[2]}

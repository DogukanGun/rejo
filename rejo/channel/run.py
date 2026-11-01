"""Run channel checks: for each company, the chain-implied revenue for its next unreported quarter, against consensus.

Pipeline per company: drivers from the link graph -> walk-forward backtest per driver (keep only those that beat
naive) -> live prediction from the kept drivers with what is public as of today -> ensemble with an interval ->
optional text signals (capped nudge) -> gap vs consensus -> stored in channel_checks. Quarters that have since
been reported are scored (actual, error) so the method has a track record."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo import events
from rejo.channel import drivers as drv
from rejo.channel import model, signals
from rejo.db import ChannelCheck, Entity, session

log = logging.getLogger("rejo.channel")
MIN_QUARTERS = 12
GAP_Z = 1.5          # |z| at or above this is a variant gap worth surfacing...
GAP_HIT = 0.6        # ...if the estimate also beat naive in at least 60% of backtest quarters
STALE_DAYS = 100     # a quarter ended this long ago should already be in the data


async def _consensus(s, ticker: str) -> dict | None:
    snap = (await s.execute(text("SELECT data, day FROM market_snapshots WHERE ticker = :t ORDER BY day DESC LIMIT 1"),
                            {"t": ticker})).first()
    if not snap:
        return None
    c = ((snap[0] or {}).get("consensus") or {}).get("0q") or {}
    return {"revenue": c.get("revenue_avg"), "growth": c.get("revenue_growth"), "low": c.get("revenue_low"), "high": c.get("revenue_high"), "n": c.get("n"),
            "eps": c.get("eps_avg"), "day": str(snap[1]), "next_earnings": (snap[0] or {}).get("next_earnings")}


async def check(eid: int, as_of: date | None = None, use_signals: bool = True, enforce_budget: bool = True) -> dict:
    as_of = as_of or date.today()
    async with session() as s:
        e = await s.get(Entity, eid)
        if not e or not e.ticker:
            return {"status": "no_ticker"}
        own = (await drv.levels(s, [e.ticker], "revenue")).get(e.ticker, {})
        own = {q: v for q, v in own.items() if v[1] <= as_of}
        if len(own) < MIN_QUARTERS:
            return {"status": "short_history", "quarters": len(own)}
        y = model.yoy(own)
        target_q = model.qshift(max(own), 1)
        # Stale data: if the quarter we would estimate ended long ago it has been reported and we lack the filing;
        # consensus then describes a later quarter, so no comparison is made.
        if model.quarter_end(target_q) + timedelta(days=STALE_DAYS) < as_of:
            return {"status": "stale", "quarter": target_q}
        base = own.get(model.qshift(target_q, -4))
        cands = await drv.candidates(s, eid)
        lv = {m: await drv.levels(s, sorted({d.ticker for d in cands if d.metric == m}), m) for m in ("revenue", "capex")}
        tested, used, dropped = {}, [], []
        for d in cands:
            x = model.yoy(lv[d.metric].get(d.ticker, {}))
            if len(x) < model.MIN_TRAIN:
                continue
            res, preds = model.backtest(d.key, y, x)
            row = {"key": d.key, "entity_id": d.entity_id, "ticker": d.ticker, "label": d.label, "relation": d.relation,
                   "metric": d.metric, "origin": d.origin, "note": d.note, "n_test": len(res.errors),
                   "mae": res.mae, "naive_mae": res.naive_mae, "kept": res.kept}
            if not res.kept:
                row["why"] = "too few test quarters" if len(res.errors) < model.MIN_TEST else "not clearly better than naive"
                dropped.append(row)
                continue
            tested[d.key] = (res, preds)
            got = model.fit(y, x, target_q, as_of + timedelta(days=1))
            if not got:
                dropped.append({**row, "kept": False, "why": "its reading for the needed quarter is not out yet"})
                continue
            f, g = got
            driver_q = model.qshift(target_q, -f.lag)
            used.append({**row, "lag": f.lag, "a": f.a, "b": f.b, "c": f.c, "r2": f.r2, "n_train": f.n, "pred_growth": g,
                         "driver_quarter": driver_q, "driver_growth": x[driver_q][0]})
        cons = await _consensus(s, e.ticker)
        bt = model.ensemble_backtest(y, tested) if tested else {"n": 0}
        values: dict = {"entity_id": eid, "ticker": e.ticker, "as_of": as_of, "quarter": target_q,
                        "base": base[0] if base else None, "backtest": bt, "drivers": used + sorted(dropped, key=lambda r: r["mae"] or 9)[:12]}
        if not used or not base:
            values.update({"status": "no_signal"})
        else:
            g, err = model.combine([(r["pred_growth"], r["mae"]) for r in used])
            sig: list[dict] = []
            if use_signals:
                rel = {r["entity_id"]: r["relation"] for r in used if r["relation"] != "peer"}
                claims = await signals.recent_claims(s, eid, list(rel))
                try:
                    sig = await signals.judge(f"{e.name} ({e.ticker})", rel, claims, enforce_budget=enforce_budget)
                except Exception as exc:  # budget or model error: the statistical estimate stands alone
                    log.info("signals %s: %s", e.ticker, exc)
            nd = signals.nudge(sig, err)
            gi = g + nd
            implied = base[0] * (1 + gi)
            # Compare growth, not levels: consensus and filings often define revenue differently (net vs gross,
            # continuing operations after a spin-off), so each growth rate is taken within its own definition.
            c, cg = (cons or {}).get("revenue"), (cons or {}).get("growth")
            if c and cg is None:
                cg = c / base[0] - 1
            last = y.get(model.qshift(target_q, -1))
            # Not the same quarter, or a spin-off/merger the two sources treat differently: no comparison.
            if cg is not None and last and abs(cg - last[0]) > max(0.35, 0.5 * abs(last[0])):
                c = cg = None
            gap = (1 + gi) / (1 + cg) - 1 if cg is not None else None
            values.update({"status": "ok", "implied": implied, "implied_growth": gi, "nudge": nd, "signals": sig,
                           "lo": base[0] * (1 + gi - model.BAND * err), "hi": base[0] * (1 + gi + model.BAND * err),
                           # consensus restated on our base, so the bar and the range are comparable
                           "consensus": base[0] * (1 + cg) if cg is not None else None, "gap": gap,
                           # z: our growth minus consensus growth, in units of the backtest error
                           "z": (gi - cg) / err if cg is not None and err else None})
            caution = None
            if cg is not None and last and abs(cg - last[0]) > 0.12:
                caution = (f"Consensus expects growth of {cg * 100:+.0f}% after {last[0] * 100:+.0f}% last quarter: a step change "
                           "that usually means a divestiture, spin-off, acquisition or known one-off the chain cannot see. Check before trusting the gap.")
            values["backtest"] = {**bt, "driver_err": err, "consensus_meta": cons, "last_growth": last[0] if last else None, "caution": caution}
        stmt = insert(ChannelCheck).values(**values)
        stmt = stmt.on_conflict_do_update(constraint="uq_channel_check", set_={k: stmt.excluded[k] for k in values if k not in ("entity_id", "quarter", "as_of")})
        await s.execute(stmt)
        await s.commit()
    return values


async def score_reported() -> int:
    """Fill actual/error for checks whose quarter has since been reported."""
    n = 0
    async with session() as s:
        open_ = (await s.scalars(select(ChannelCheck).where(ChannelCheck.actual.is_(None), ChannelCheck.status == "ok"))).all()
        tks = sorted({c.ticker for c in open_})
        lv = await drv.levels(s, tks, "revenue") if tks else {}
        for c in open_:
            got = lv.get(c.ticker, {}).get(c.quarter)
            if got and c.implied:
                c.actual = got[0]
                c.error = c.implied / got[0] - 1
                c.resolved_at = datetime.now(timezone.utc)
                n += 1
        await s.commit()
    return n


def is_gap(r: dict) -> bool:
    return (r.get("status") == "ok" and r.get("z") is not None and abs(r["z"]) >= GAP_Z
            and (r.get("backtest") or {}).get("beats_naive", 0) >= GAP_HIT)


async def run_all(only: list[int] | None = None, use_signals: bool = True, enforce_budget: bool = True) -> dict:
    async with session() as s:
        ids = only or [eid for (eid,) in (await s.execute(text("""
            SELECT e.id FROM entities e WHERE e.in_universe AND e.ticker IS NOT NULL
              AND (SELECT count(*) FROM fundamentals f WHERE f.ticker = e.ticker AND f.metric_key = 'revenue' AND f.period = 'Q') >= :m
            ORDER BY e.market_cap DESC NULLS LAST"""), {"m": MIN_QUARTERS})).all()]
    stats = {"companies": len(ids), "ok": 0, "no_signal": 0, "stale": 0, "short": 0, "gaps": 0, "scored": await score_reported()}
    gaps = []
    for eid in ids:
        try:
            r = await check(eid, use_signals=use_signals, enforce_budget=enforce_budget)
        except Exception as exc:
            log.warning("channel check %s failed: %s", eid, exc)
            continue
        st = r.get("status")
        stats[st if st in ("ok", "no_signal", "stale") else "short"] += 1
        if is_gap(r):
            stats["gaps"] += 1
            gaps.append({"entity_id": eid, "ticker": r["ticker"], "gap": r["gap"], "z": r["z"], "quarter": r["quarter"]})
    if gaps:
        await events.publish("channel.gap", gaps=gaps[:50])
    log.info("channel checks: %s", stats)
    return stats

"""Events worth transmitting, from the last weeks:

  earnings  a print (earnings_history), shock = the source's two-day abnormal move
  move      a >3-sigma abnormal day that has act/investigate evidence on the company that day or the day before
  claim     act-grade evidence with a direction on a covered company whose price has NOT reacted yet: the shock is the
            claim's direction times the company's typical earnings-day move, marked as hypothetical until prices move
  upcoming  a scheduled print in the next 10 days: shock = +/- the company's typical earnings move (who moves if it
            beats or misses)
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import TransmissionEvent, session
from rejo.transmission.returns import Panel

LOOKBACK = 30
MOVE_SIGMA = 3.0


async def typical_print_move(p: Panel, ticker: str, s) -> float | None:
    """Median absolute two-day abnormal move on the company's past prints."""
    days = [d for (d,) in (await s.execute(text("""SELECT reaction_day FROM earnings_history WHERE ticker = :t AND eps_actual IS NOT NULL
        ORDER BY reaction_day DESC LIMIT 12"""), {"t": ticker})).all()]
    mv = [abs(m) for d in days if (m := p.window(ticker, d, 2)) is not None]
    return float(np.median(mv)) if len(mv) >= 3 else None


async def detect(p: Panel, today: date | None = None, lookback: int = LOOKBACK) -> int:
    today = today or p.days[-1]
    since = today - timedelta(days=lookback)
    rows: list[dict] = []
    async with session() as s:
        ents = {t: (i, n) for i, t, n in (await s.execute(text("SELECT id, ticker, name FROM entities WHERE in_universe AND ticker IS NOT NULL"))).all()}
        for tk, day, eps, est, sur in (await s.execute(text("""SELECT ticker, reaction_day, eps_actual, eps_est, surprise FROM earnings_history
                WHERE reaction_day BETWEEN :a AND :b AND eps_actual IS NOT NULL"""), {"a": since, "b": today})).all():
            if tk not in ents:
                continue
            m = p.window(tk, day, 2) if p.first_on_or_after(day) is not None and p.first_on_or_after(day) + 2 <= len(p.days) else p.window(tk, day, 1)
            if m is None or abs(m) < 0.01:
                continue
            eid, name = ents[tk]
            beat = "beat" if (sur or 0) > 0 else "missed" if (sur or 0) < 0 else "reported"
            # The reported quarter itself (SEC XBRL) is the excerpt behind an earnings event.
            xbrl = await s.scalar(text("""SELECT id FROM claims WHERE source_id = 'rejo:sec-xbrl' AND :e = ANY(entity_ids)
                AND metric_key IN ('eps_diluted', 'revenue') AND as_of BETWEEN :a AND :b
                ORDER BY (metric_key = 'eps_diluted') DESC, as_of DESC LIMIT 1"""),
                {"e": eid, "a": day - timedelta(days=75), "b": day + timedelta(days=3)})
            rows.append({"entity_id": eid, "day": day, "kind": "earnings", "nature": "general", "shock": m, "direction": int(np.sign(m)),
                         "claim_id": xbrl,
                         "title": f"{name} {beat} ({sur:+.1f}% EPS surprise); stock {m * 100:+.1f}% vs sector" if sur is not None
                         else f"{name} reported; stock {m * 100:+.1f}% vs sector", "meta": {"surprise": sur, "eps": eps, "est": est}})
        # Big abnormal moves with evidence behind them (not earnings days).
        earn = {(t, d) for t, d in (await s.execute(text("SELECT ticker, reaction_day FROM earnings_history WHERE reaction_day >= :a"), {"a": since})).all()}
        i0 = p.first_on_or_after(since)
        for tk, (eid, name) in ents.items():
            j = p.tix.get(tk)
            if j is None or i0 is None:
                continue
            for i in range(i0, len(p.days)):
                a = p.abn[i, j]
                if np.isnan(a):
                    continue
                v = p.vol(tk, p.days[i])
                if not v or abs(a) < MOVE_SIGMA * v or (tk, p.days[i]) in earn:
                    continue
                c = (await s.execute(text("""SELECT id, text FROM claims WHERE :e = ANY(entity_ids) AND decision IN ('act','investigate')
                    AND source_id NOT IN ('rejo:sec-xbrl','rejo:market-data','rejo:company-signals')
                    AND coalesce(as_of, created_at::date) BETWEEN :a AND :b ORDER BY score DESC NULLS LAST LIMIT 1"""),
                    {"e": eid, "a": p.days[i] - timedelta(days=1), "b": p.days[i]})).first()
                if not c:
                    continue
                rows.append({"entity_id": eid, "day": p.days[i], "kind": "move", "nature": "general", "shock": float(a),
                             "direction": int(np.sign(a)), "title": f"{name} {a * 100:+.1f}% vs sector: {c[1][:160]}", "claim_id": c[0],
                             "meta": {"sigma": round(abs(a) / v, 1)}})
        # Directional evidence that prices have not reacted to yet (hypothetical until they do).
        for cid, eid, ctext, direction, tk in (await s.execute(text("""
                SELECT c.id, e.id, c.text, c.direction, e.ticker FROM claims c JOIN entities e ON e.id = c.entity_ids[1]
                WHERE c.decision = 'act' AND c.created_at > now() - interval '2 days' AND c.direction IN ('up','down')
                  AND e.in_universe AND e.ticker IS NOT NULL AND c.source_id NOT IN ('rejo:sec-xbrl','rejo:market-data','rejo:company-signals')
                ORDER BY c.score DESC LIMIT 60"""))).all():
            v = p.vol(tk, today)
            moved = p.between(tk, today - timedelta(days=1), today)
            if v is None or (moved is not None and abs(moved) > 1.5 * v):
                continue
            typ = await typical_print_move(p, tk, s) or 2 * v
            sign = 1 if direction == "up" else -1
            rows.append({"entity_id": eid, "day": today, "kind": "claim", "nature": "general", "shock": sign * typ * 0.5,
                         "direction": sign, "title": ctext[:220], "claim_id": cid, "meta": {"hypothetical": True}})
        # Scheduled prints: who moves if it beats or misses.
        for tk, day in (await s.execute(text("""SELECT ticker, reaction_day FROM earnings_history WHERE eps_actual IS NULL
                AND reaction_day BETWEEN :a AND :b"""), {"a": today, "b": today + timedelta(days=10)})).all():
            if tk not in ents:
                continue
            typ = await typical_print_move(p, tk, s)
            if not typ:
                continue
            eid, name = ents[tk]
            rows.append({"entity_id": eid, "day": day, "kind": "upcoming", "nature": "general", "shock": typ, "direction": 0,
                         "title": f"{name} reports {day:%a %d %b}: typical move ±{typ * 100:.1f}%", "meta": {"typical": typ}})
        for r in rows:
            st = insert(TransmissionEvent).values(**{"claim_id": None, "meta": {}, **r})
            await s.execute(st.on_conflict_do_update(constraint="uq_transmission_event",
                                                     set_={k: st.excluded[k] for k in ("shock", "direction", "title", "meta", "claim_id")}))
        await s.commit()
    return len(rows)

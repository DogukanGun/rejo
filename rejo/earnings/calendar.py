"""Upcoming prints across the universe, from the latest market snapshot per ticker, with why each one matters to us."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from rejo.channel.run import is_gap
from rejo.auth import uid
from rejo.db import session


async def upcoming(days: int = 35, back: int = 3, only_covered: bool = False) -> list[dict]:
    async with session() as s:
        rows = (await s.execute(text("""
            WITH snap AS (
              SELECT DISTINCT ON (ticker) ticker, data FROM market_snapshots ORDER BY ticker, day DESC),
            cov AS (
              SELECT DISTINCT unnest(p.entity_ids) eid FROM pillars p JOIN theses t ON t.id = p.thesis_id
              WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review')
              UNION SELECT DISTINCT unnest(f.entity_ids) FROM falsifiers f JOIN theses t ON t.id = f.thesis_id
              WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review') AND f.status = 'open'),
            cc AS (
              SELECT DISTINCT ON (entity_id) entity_id, quarter, implied, consensus, gap, z, status, backtest FROM channel_checks
              ORDER BY entity_id, as_of DESC)
            SELECT e.id entity_id, e.name, e.ticker, e.sector, e.market_cap, (snap.data->>'next_earnings')::date report_date,
                   snap.data->'consensus'->'0q' consensus, snap.data->'surprises' surprises,
                   e.id IN (SELECT eid FROM cov) in_thesis,
                   EXISTS (SELECT 1 FROM watchlist_entities w JOIN watchlists wl ON wl.id = w.watchlist_id
                     WHERE w.entity_id = e.id AND wl.user_id = :u) watched,
                   cc.quarter cc_quarter, cc.implied, cc.gap, cc.z, cc.status cc_status, (cc.backtest->>'beats_naive')::float cc_hit,
                   (SELECT stage FROM earnings_preps ep WHERE ep.entity_id = e.id AND ep.report_date = (snap.data->>'next_earnings')::date
                    ORDER BY CASE stage WHEN 'post' THEN 0 WHEN 'day' THEN 1 ELSE 2 END LIMIT 1) prep_stage
            FROM snap JOIN entities e ON e.ticker = snap.ticker
            LEFT JOIN cc ON cc.entity_id = e.id
            WHERE snap.data->>'next_earnings' IS NOT NULL
              AND (snap.data->>'next_earnings')::date BETWEEN :a AND :b
            ORDER BY report_date, e.market_cap DESC NULLS LAST"""),
            {"a": date.today() - timedelta(days=back), "b": date.today() + timedelta(days=days), "u": uid()})).mappings().all()
    out = []
    for r in rows:
        d = dict(r)
        d["matters"] = [m for m, on in (("live thesis", d["in_thesis"]), ("watchlist", d["watched"]),
                                         ("channel gap", is_gap({"status": d["cc_status"], "z": d["z"], "backtest": {"beats_naive": d["cc_hit"] or 0}}))) if on]
        if only_covered and not d["matters"]:
            continue
        out.append(d)
    return out

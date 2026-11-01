"""Post-mortem: once a prepped quarter is reported, score it against the consensus and our bar frozen in the prep
sheet, and list what it did to the theses. Code only: the numbers come from the filing data (fundamentals), the
thesis moves from belief_updates since the report date."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo import events
from rejo.channel.drivers import levels
from rejo.channel.run import score_reported
from rejo.db import EarningsPrep, session

log = logging.getLogger("rejo.earnings")


def verdict(actual: float | None, ref: float | None, band: float = 0.01) -> str | None:
    if actual is None or not ref:
        return None
    d = actual / ref - 1
    return "beat" if d > band else "miss" if d < -band else "in line"


async def run(lookback_days: int = 21) -> dict:
    stats = {"checked": 0, "written": 0}
    await score_reported()
    async with session() as s:
        preps = (await s.scalars(select(EarningsPrep).where(
            EarningsPrep.stage.in_(["pre", "day"]), EarningsPrep.report_date <= date.today(),
            EarningsPrep.report_date >= date.today() - timedelta(days=lookback_days)))).all()
        done = {(e, d) for e, d in (await s.execute(text("SELECT entity_id, report_date FROM earnings_preps WHERE stage = 'post'"))).all()}
        latest: dict = {}
        for p in preps:
            k = (p.entity_id, p.report_date)
            if k in done:
                continue
            if k not in latest or (p.stage == "day" and latest[k].stage == "pre"):
                latest[k] = p
        for (eid, rdate), p in latest.items():
            stats["checked"] += 1
            d = p.data or {}
            quarter = (d.get("channel") or {}).get("quarter")
            lv = (await levels(s, [p.ticker], "revenue")).get(p.ticker, {})
            eps = (await levels(s, [p.ticker], "eps_diluted")).get(p.ticker, {})
            # The reported quarter: the channel check's quarter if we had one, else the newest one filed after the print.
            q = quarter if quarter in lv else next((q for q, (_, f) in sorted(lv.items(), reverse=True) if f >= rdate - timedelta(days=2)), None)
            if not q or q not in lv:
                continue
            actual = lv[q][0]
            cons = (d.get("consensus") or {}).get("revenue")
            ch = d.get("channel") or {}
            bar = ch.get("implied") if ch.get("status") == "ok" else None
            moves = [dict(r) for r in (await s.execute(text("""
                SELECT b.thesis_id, t.title,
                       (array_agg(b.thesis_p_before ORDER BY b.created_at))[1] p_before,
                       (array_agg(b.thesis_p_after ORDER BY b.created_at DESC))[1] p_after, count(*) n
                FROM belief_updates b JOIN theses t ON t.id = b.thesis_id
                WHERE b.thesis_id = ANY(:t) AND b.created_at >= :d GROUP BY 1, 2"""),
                {"t": [t["id"] for t in d.get("theses", [])], "d": datetime.combine(rdate - timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)})).mappings().all()]
            post = {
                "quarter": q, "actual_revenue": actual, "consensus_revenue": cons, "our_bar": bar,
                "vs_consensus": (actual / cons - 1) if cons else None, "vs_bar": (actual / bar - 1) if bar else None,
                "verdict_consensus": verdict(actual, cons), "verdict_bar": verdict(actual, bar),
                "bar_closer": (abs(actual - bar) < abs(actual - cons)) if bar and cons else None,
                "eps_actual": eps.get(q, (None,))[0], "eps_consensus": (d.get("consensus") or {}).get("eps"),
                "theses": [{"id": m["thesis_id"], "title": m["title"], "p_before": m["p_before"], "p_after": m["p_after"], "updates": m["n"]} for m in moves],
                "prep_id": p.id,
            }
            values = {"entity_id": eid, "ticker": p.ticker, "report_date": rdate, "stage": "post", "data": {**d, "post": post},
                      "memo": p.memo, "updated_at": datetime.now(timezone.utc)}
            stmt = insert(EarningsPrep).values(**values)
            await s.execute(stmt.on_conflict_do_update(constraint="uq_earnings_prep", set_={k: stmt.excluded[k] for k in ("data", "updated_at")}))
            stats["written"] += 1
            await events.publish("earnings.post", entity_id=eid, ticker=p.ticker, verdict=post["verdict_consensus"],
                                 vs_consensus=post["vs_consensus"], vs_bar=post["vs_bar"])
        await s.commit()
    return stats

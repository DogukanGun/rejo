"""Lead-lag between linked listed companies: does the leader's daily return predict the follower's k days later?

Returns are aligned on common trading days; corr(r_leader[t], r_follower[t+k]) for k = 0..5. A link 'leads' when
some k>=1 beats both a small floor and the same-day correlation's tail. Purely descriptive: it tells the analyst how
fast this read-across has historically been priced, not a trading signal.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.api.routers.prices import history
from rejo.db import Entity, EntityLink, LeadLag, session


def xcorr(a: list[float], b: list[float], max_lag: int = 5) -> list[float]:
    import statistics as st

    out = []
    for k in range(max_lag + 1):
        x, y = a[: len(a) - k], b[k:]
        if len(x) < 30:
            out.append(0.0)
            continue
        try:
            out.append(st.correlation(x, y))
        except st.StatisticsError:
            out.append(0.0)
    return out


def returns(pts: list[dict]) -> dict[str, float]:
    return {pts[i]["date"]: pts[i]["close"] / pts[i - 1]["close"] - 1 for i in range(1, len(pts)) if pts[i - 1]["close"]}


async def compute() -> int:
    async with session() as s:
        rows = (await s.execute(select(EntityLink.src, EntityLink.dst).where(EntityLink.kind.in_(["supplier_of", "competitor_of", "partner_of"]), EntityLink.origin != "proposed"))).all()
        tick = dict((await s.execute(select(Entity.id, Entity.ticker).where(Entity.ticker.is_not(None)))).all())
    pairs = sorted({(tick[a], tick[b]) for a, b in rows if a in tick and b in tick})
    cache: dict[str, dict[str, float]] = {}
    for t in {x for p in pairs for x in p}:
        cache[t] = returns(await history(t, "1y"))
        await asyncio.sleep(0)
    n = 0
    async with session() as s:
        for lead, follow in pairs:
            for a, b in ((lead, follow), (follow, lead)):
                ra, rb = cache.get(a, {}), cache.get(b, {})
                days = sorted(set(ra) & set(rb))
                if len(days) < 60:
                    continue
                xc = xcorr([ra[d] for d in days], [rb[d] for d in days])
                k = max(range(1, len(xc)), key=lambda i: xc[i])
                await s.execute(insert(LeadLag).values(leader=a, follower=b, best_lag=k, corr=round(xc[k], 4), corr_lag0=round(xc[0], 4),
                                                       n=len(days), updated_at=datetime.now(timezone.utc))
                                .on_conflict_do_update(index_elements=[LeadLag.leader, LeadLag.follower],
                                                       set_={"best_lag": k, "corr": round(xc[k], 4), "corr_lag0": round(xc[0], 4),
                                                             "n": len(days), "updated_at": datetime.now(timezone.utc)}))
                n += 1
        await s.commit()
    return n

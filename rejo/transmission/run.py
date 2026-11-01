"""Transmission loop: refresh events and gaps (every 15 min), outcomes and earnings dates (daily), recalibrate (weekly)."""

from __future__ import annotations

import logging

from rejo import events as bus
from rejo.transmission import calibrate, earnings, events, gap, graph, returns

log = logging.getLogger("rejo.transmission")


async def tick(reload_prices: bool = False) -> dict:
    p = await returns.load(force=reload_prices)
    g = await graph.load()
    n = await events.detect(p)
    st = await gap.compute(p, g)
    closed = await gap.outcomes(p)
    if st.get("open"):
        await bus.publish("transmission.updated", open=st["open"], events=n)
    return {"events": n, **st, "closed": closed}


async def daily() -> dict:
    return {"earnings": await earnings.refresh(), **await tick(reload_prices=True)}


async def weekly() -> dict:
    await returns.load(force=True)
    rows = await calibrate.fit()
    return {"classes": len({r["link_class"] for r in rows}), "tradable": sorted({r["link_class"] for r in rows if r["tradable"]})}

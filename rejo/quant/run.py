"""Refresh the numbers for every tracked ticker, then push new readings through the same pipeline as news:
score -> kill facts -> beliefs -> read-across."""

from __future__ import annotations

import asyncio
import logging
from datetime import date

import httpx
from sqlalchemy import select

from rejo import events
from rejo.db import Entity, session
from rejo.quant import derive, market, publish, sec

log = logging.getLogger("rejo.quant")


async def tickers() -> list[str]:
    async with session() as s:
        return sorted((await s.scalars(select(Entity.ticker).where(Entity.ticker.is_not(None)))).all())


STALE_DAYS = 130


def _stale(series: dict) -> bool:
    """The newest SEC revenue quarter ended so long ago that a newer one must have been filed."""
    ends = series.get("revenue", {}).get("quarters", {})
    return bool(ends) and (date.today() - date.fromisoformat(max(ends))).days > STALE_DAYS


def _newer(series: dict, other: dict) -> dict:
    """The quarters in `other` that end after the newest SEC quarter of the same metric."""
    out = {}
    for m, v in other.items():
        have = series.get(m, {}).get("quarters", {})
        cut = max(have) if have else max(series.get("revenue", {}).get("quarters", {}) or [""])
        qs = {e: x for e, x in v["quarters"].items() if e > cut}
        if qs:
            out[m] = {"unit": v["unit"], "quarters": qs}
    return out


async def refresh(only: list[str] | None = None, snapshots: bool = True, fundamentals: bool = True,
                  concurrency: int = 1, run_downstream: bool = True) -> dict:
    tks = only or await tickers()
    stats = {"tickers": len(tks), "sec": 0, "fallback": 0, "snapshots": 0, "claims": 0, "errors": []}
    new: list[int] = []
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        async def one(tk: str) -> None:
            async with sem:
                try:
                    if fundamentals:
                        series, source = await sec.facts(client, tk), "sec-xbrl"
                        if len(series.get("revenue", {}).get("quarters", {})) < 4:
                            series, source = await asyncio.to_thread(market.quarterly_statements, tk), "yfinance"
                            stats["fallback"] += 1
                        else:
                            stats["sec"] += 1
                        fill: dict = {}
                        if source == "sec-xbrl" and _stale(series):
                            # SEC's companyfacts can lag for months: newer quarters come from the market-data statements,
                            # stored under that (tier B) source, never relabelled as filings.
                            fill = _newer(series, await asyncio.to_thread(market.quarterly_statements, tk))
                            stats["filled"] = stats.get("filled", 0) + bool(fill)
                        if series:
                            both = {m: {**v["quarters"], **fill.get(m, {}).get("quarters", {})} for m, v in series.items()}
                            d = derive.derive({m: {e: x["value"] for e, x in qs.items()} for m, qs in both.items()})
                            cut = max(series.get("revenue", {}).get("quarters", {}) or [""])
                            cik = await sec.cik(client, tk) if source == "sec-xbrl" else None
                            new.extend(await publish.store_quarters(tk, series, {m: {e: x for e, x in v.items() if e <= cut} for m, v in d.items()}, source, cik))
                            if fill:
                                new.extend(await publish.store_quarters(tk, fill, {m: {e: x for e, x in v.items() if e > cut} for m, v in d.items()}, "yfinance"))
                    if snapshots:
                        snap = await asyncio.to_thread(market.snapshot, tk)
                        new.extend(await publish.store_snapshot(tk, snap))
                        stats["snapshots"] += 1
                except Exception as exc:
                    log.warning("quant %s failed: %s", tk, exc)
                    stats["errors"].append(f"{tk}: {type(exc).__name__}: {exc}"[:200])
                await asyncio.sleep(0.25)  # SEC fair access: well under 10 requests/second overall

        await asyncio.gather(*(one(tk) for tk in tks))
    stats["claims"] = len(new)
    if new and run_downstream:
        await downstream(new)
    log.info("quant refresh: %s", stats)
    return stats


async def downstream(claim_ids: list[int]) -> dict:
    """New readings take the same path as news: scored, matched against kill facts, judged against pillars, rippled."""
    from rejo.beliefs.update import apply as apply_beliefs
    from rejo.evidence import score
    from rejo.ripple import propagate
    from rejo.thesis import monitor

    await score.score_pending()
    m = await monitor.run()
    for ev in m.pop("new_events", []):
        await events.publish("thesis.event", **ev)
    b = await apply_beliefs(claim_ids, max_judge=60)
    for u in b.pop("new", []):
        await events.publish("belief.update", **u)
    rip = await propagate.run(claim_ids)
    from rejo.notes import dirty

    await dirty.claims(claim_ids)
    for r in rip:
        await dirty.pair(r["from_entity"], r["to_entity"])
    await events.publish("claim.new", claim_ids=claim_ids[:500], act=0, entity_ids=[])
    return {"monitor": m, "beliefs": b.get("updates"), "ripples": len(rip)}

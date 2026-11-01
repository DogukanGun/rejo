"""The realtime processor: reacts to `item.new` on the event bus within seconds.

item.new -> (debounce 3s, batch) -> extract -> score -> monitor
         -> publishes claim.new, and thesis.event for every falsifier that fires.
every 6 h    -> quant refresh: reported quarters (SEC XBRL) + consensus/valuation, as verified claims.
every 10 min -> living notes: rewrite company/edge notes touched by new evidence (each at most hourly).
every 30 min -> autothesis tick: write/revise theses for topics with enough evidence (daily-capped).
continuous   -> evidence harness: verify staged claims against their original sources (rejo/harness, own budget).

Runs next to the API and the X stream:
    uv run python -m rejo.realtime
"""

from __future__ import annotations

import asyncio
import time
import logging

from sqlalchemy import func, select

from rejo import events, llm
from rejo.config import settings
from rejo.db import Claim, Item, session
from rejo.evidence import entities, extract, score
from rejo.thesis import monitor

log = logging.getLogger("rejo.realtime")
DEBOUNCE_S = 3.0
AUTO_EVERY_S = 30 * 60   # autonomous thesis tick
QUANT_EVERY_S = 6 * 3600  # fundamentals (SEC XBRL) + market expectations
NOTES_EVERY_S = 10 * 60   # living notes: rebuild dirty ones (each at most hourly)
CHAIN_EVERY_S = 3 * 3600
SUPPLY_EVERY_S = 10 * 60  # supply research: a few companies per tick until the research budget is spent
BATCH = 600              # items extracted per pass; a full pass immediately triggers the next one
TIDY_EVERY_S = 30 * 60    # extraction queue: drop superseded market snapshots, mark week-old headlines stale
_tidied = -1e9


async def process() -> dict:
    async with session() as s:
        before = await s.scalar(select(func.coalesce(func.max(Claim.id), 0)))
    global _tidied
    if time.monotonic() - _tidied > TIDY_EVERY_S:
        _tidied = time.monotonic()
        log.info("queue: %s", await extract.tidy_queue())
    n_markets = await extract.extract_markets()
    ex = await extract.extract_pending(limit=BATCH, concurrency=16) if llm.available() else {"skipped": "no LLM key"}
    if isinstance(ex, dict):
        ex["markets"] = n_markets
    from rejo.truth import checks as truth

    async with session() as s:
        unchecked = (await s.scalars(select(Claim.id).where(Claim.status.is_(None)).limit(2000))).all()
    if unchecked:
        await truth.run(list(unchecked))
    await score.score_pending()
    async with session() as s:
        new = (await s.execute(select(Claim.id, Claim.decision, Claim.entity_ids).where(Claim.id > before))).all()
    from rejo.harness import gate

    staged = await gate.stage([i for i, _, _ in new])  # primary passes; the rest waits for the verifier
    if new:
        await events.publish("claim.new", claim_ids=[i for i, _, _ in new], act=sum(1 for _, d, _ in new if d == "act"),
                             entity_ids=sorted({e for _, _, ids in new for e in (ids or [])})[:300])
    alerts = await evaluate_alerts()
    m = await monitor.run()
    for ev in m.pop("new_events", []):
        await events.publish("thesis.event", **ev)
    from rejo.beliefs.update import apply as apply_beliefs

    b = await apply_beliefs([i for i, _, _ in new])
    for u in b.pop("new", []):
        await events.publish("belief.update", **u)
    m["beliefs"] = b
    from rejo.ripple import propagate

    rip = await propagate.run([i for i, _, _ in new])
    for r in rip[:100]:
        await events.publish("ripple.new", **r)
    m["ripples"] = len(rip)
    from rejo.notes import dirty

    m["notes_dirtied"] = await dirty.claims([i for i, _, _ in new])
    for r in rip:
        await dirty.pair(r["from_entity"], r["to_entity"])
    return {"extract": ex, "claims": len(new), "gate": staged, "alerts": alerts, "monitor": m}


async def evaluate_alerts() -> int:
    """Each alerting saved search sees only claims newer than its cursor; hits are stored and announced."""
    from sqlalchemy.dialects.postgresql import insert

    from rejo.api.routers.claims import conditions_from
    from rejo.db import AlertHit, SavedSearch, Source

    total = 0
    async with session() as s:
        top = await s.scalar(select(func.coalesce(func.max(Claim.id), 0)))
        for ss in (await s.scalars(select(SavedSearch).where(SavedSearch.alert.is_(True)))).all():
            if top <= ss.last_seen_claim_id:
                continue
            ids = (await s.scalars(select(Claim.id).join(Source, Source.id == Claim.source_id)
                                   .where(Claim.id > ss.last_seen_claim_id, Claim.id <= top, *conditions_from(ss.params))
                                   .order_by(Claim.id).limit(200))).all()
            for cid in ids:
                await s.execute(insert(AlertHit).values(search_id=ss.id, claim_id=cid).on_conflict_do_nothing())
            ss.last_seen_claim_id = top
            await s.commit()
            if ids:
                total += len(ids)
                await events.publish("alert.hit", search_id=ss.id, search_name=ss.name, n=len(ids), claim_ids=list(ids)[:50])
    return total


async def run(only: str | None = None) -> None:
    async with session() as s:
        await entities.seed(s)
        # Items a crashed run left mid-extraction go back to the queue.
        await s.execute(Item.__table__.update().where(Item.extract_status == "working").values(extract_status="pending"))
        await s.commit()
    log.info("realtime processor listening")
    pending = asyncio.Event()

    async def listener() -> None:
        async for ev in events.subscribe():
            if ev.get("kind") == "item.new":
                pending.set()

    async def worker() -> None:
        while True:
            await pending.wait()
            await asyncio.sleep(DEBOUNCE_S)  # let a burst of items land, then process them as one batch
            pending.clear()
            try:
                res = await process()
                log.info("processed: %s", res)
                ex = res["extract"]
                if isinstance(ex, dict) and ex.get("items", 0) >= BATCH // 2 and not ex.get("budget_stop"):
                    pending.set()  # backlog: keep draining without waiting for a new event
            except Exception:
                log.exception("realtime batch failed; will retry on next event")

    async def auto() -> None:
        from rejo.autothesis import run as autothesis

        await asyncio.sleep(60)  # let the first batch drain
        while True:
            try:
                log.info("autothesis: %s", await autothesis.tick())
            except Exception:
                log.exception("autothesis tick failed")
            await asyncio.sleep(AUTO_EVERY_S)

    async def quant() -> None:
        from rejo.quant import run as quant_run
        from rejo.universe import prices

        await asyncio.sleep(120)
        while True:
            try:
                log.info("prices: %s", await prices.refresh("5d"))
                log.info("quant: %s", await quant_run.refresh())
            except Exception:
                log.exception("quant refresh failed")
            await asyncio.sleep(QUANT_EVERY_S)

    async def notes() -> None:
        from rejo.notes import run as notes_run, store

        await asyncio.sleep(90)
        while True:
            try:
                await store.ensure_all()  # new universe companies / newly stated links get a note row
                log.info("notes: %s", await notes_run.rebuild())
            except Exception:
                log.exception("notes rebuild failed")
            await asyncio.sleep(NOTES_EVERY_S)

    async def transmission() -> None:
        """Events -> linked names -> gaps (every 15 min); outcomes + earnings dates daily; recalibration weekly."""
        from datetime import date as _date

        from rejo.transmission import run as tr

        await asyncio.sleep(150)
        last_daily, last_weekly = None, None
        while True:
            try:
                if last_daily != _date.today():
                    log.info("transmission daily: %s", await tr.daily())
                    last_daily = _date.today()
                    if last_weekly is None or (_date.today() - last_weekly).days >= 7:
                        log.info("transmission calibration: %s", await tr.weekly())
                        last_weekly = _date.today()
                else:
                    log.info("transmission: %s", await tr.tick())
            except Exception:
                log.exception("transmission tick failed")
            await asyncio.sleep(15 * 60)

    async def supply() -> None:
        """Deep supply-chain research across the universe, under its own daily budget."""
        from rejo.supplychain import run as supply_run

        await asyncio.sleep(30 if only else 240)
        while True:
            try:
                n = settings().research_concurrency
                out = await supply_run.tick(max_companies=max(4, n * 2))
                log.info("supply research: %s", out)
                if n > 1 and out.get("done") and not out.get("stopped"):
                    continue   # parallel mode: keep going while there is work and budget
            except Exception:
                log.exception("supply research tick failed")
            await asyncio.sleep(SUPPLY_EVERY_S)

    async def outreach() -> None:
        """Scheduled sales emails go out one at a time, spaced out, in the recipient's working hours."""
        from rejo.outreach import send as outreach_send

        await asyncio.sleep(60)
        purged_on = None
        while True:
            try:
                if purged_on != time.strftime("%Y-%m-%d"):
                    purged_on = time.strftime("%Y-%m-%d")
                    if n := await outreach_send.purge():
                        log.info("outreach: purged %s firms past retention", n)
                out = await outreach_send.tick()
                if out.get("sent") or out.get("blocked"):
                    log.info("outreach: %s", out)
            except Exception:
                log.exception("outreach tick failed")
            await asyncio.sleep(60)

    async def chain() -> None:
        """Daily channel checks; earnings prep sheets before covered prints; post-mortems after them."""
        from datetime import date as _date

        from rejo.channel import run as channel_run
        from rejo.earnings import postmortem, prep

        last_day = None
        await asyncio.sleep(300)
        while True:
            try:
                if last_day != _date.today():
                    log.info("channel: %s", await channel_run.run_all())
                    last_day = _date.today()
                log.info("earnings prep: %s", await prep.due())
                log.info("earnings post: %s", await postmortem.run())
            except Exception:
                log.exception("channel/earnings tick failed")
            await asyncio.sleep(CHAIN_EVERY_S)

    async def harness() -> None:
        """Claim verification against original sources (rejo/harness), under its own daily budget."""
        from rejo.harness import worker as harness_worker

        await harness_worker.run_forever()

    if only == "supply":  # the research service: its own process (and CPU core), so PDF parsing never stalls extraction
        await supply()
        return
    pending.set()  # drain anything that arrived while we were down
    loops = [listener(), worker(), auto(), quant(), notes(), chain(), transmission(), harness(), outreach()]
    if not settings().research_separate:
        loops.append(supply())
    await asyncio.gather(*loops)


def main() -> None:
    import sys

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(run("supply" if "--supply-only" in sys.argv else None))


if __name__ == "__main__":
    main()

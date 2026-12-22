"""The loop: fetch -> extract -> score -> monitor. One pass with --once, or scheduled.

    uv run python -m rejo.worker --once                  # full pass
    uv run python -m rejo.worker --once --steps fetch    # just fetching
    uv run python -m rejo.worker                         # every hour (fetch) / 15 min (extract->score->monitor)

Extraction and monitoring need XAI_API_KEY (Grok); without it those steps are skipped
and the run says so instead of failing.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections import Counter

from rejo import llm
from rejo.config import settings
from rejo.db import session
from rejo.evidence import entities, extract, score
from rejo.store import ingest
from rejo.thesis import monitor

log = logging.getLogger("rejo.worker")
STEPS = ("fetch", "extract", "score", "monitor", "quant", "autothesis")


async def run_once(steps=STEPS, channel: str | None = None, extract_limit: int = 300, window_days: int | None = None) -> dict:
    out: dict = {}
    if "fetch" in steps and settings().feed_poller and channel != "X":
        out["fetch"] = "feeds: sources are polled live by rejo.feeds"   # this job then sweeps X only
        if channel is None:
            out["x"] = await ingest.fetch_x()
            log.info("x: %s", out["x"])
    elif "fetch" in steps:
        runs = await ingest.fetch_all(channel=channel, window_days=window_days)
        out["fetch"] = {"sources": len(runs), "status": dict(Counter(r.status for r in runs)),
                        "items": sum(r.n_items for r in runs), "new": sum(r.n_new for r in runs)}
        log.info("fetch: %s", out["fetch"])
        if channel in (None, "X"):
            out["x"] = await ingest.fetch_x()
            log.info("x: %s", out["x"])
    have_llm = llm.available()
    if "extract" in steps:
        if have_llm:
            async with session() as s:
                await entities.seed(s)
            out["extract"] = await extract.extract_pending(limit=extract_limit)
        else:
            out["extract"] = "skipped: XAI_API_KEY not set"
        log.info("extract: %s", out["extract"])
    if "score" in steps:
        from rejo.truth import checks as truth

        out["truth"] = await truth.run()
        log.info("truth: %s", out["truth"])
        out["score"] = await score.score_pending()
        log.info("score: %s claims", out["score"])
    if "monitor" in steps:
        out["monitor"] = await monitor.run()
        log.info("monitor: %s", out["monitor"])
    if "quant" in steps:
        from rejo.quant import run as quant_run

        out["quant"] = await quant_run.refresh()
        log.info("quant: %s", out["quant"])
    if "autothesis" in steps:
        from rejo.autothesis import run as autothesis

        out["autothesis"] = await autothesis.tick()
        log.info("autothesis: %s", out["autothesis"])
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--steps", default=",".join(STEPS))
    ap.add_argument("--channel")
    ap.add_argument("--extract-limit", type=int, default=300)
    ap.add_argument("--window-days", type=int)
    a = ap.parse_args()
    steps = tuple(a.steps.split(","))
    if a.once:
        asyncio.run(run_once(steps, a.channel, a.extract_limit, a.window_days))
        return

    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    async def forever() -> None:
        sched = AsyncIOScheduler()
        sched.add_job(run_once, "interval", hours=1, args=[("fetch",)], max_instances=1, coalesce=True)
        # With the realtime processor running, run the worker as `--steps fetch`: extraction then happens there only.
        if "extract" in steps:
            sched.add_job(run_once, "interval", minutes=15, args=[("extract", "score", "monitor")], max_instances=1, coalesce=True)
        from rejo.chain.rules import run_all as chain_run   # strategies propose, intents in flight get their status

        from rejo.chain.publish import run as chain_publish   # on-chain readings -> claims -> kill facts, beliefs

        sched.add_job(chain_run, "interval", minutes=2, max_instances=1, coalesce=True)
        sched.add_job(chain_publish, "interval", hours=6, max_instances=1, coalesce=True)
        from datetime import UTC, datetime

        from rejo.chain.logos import fetch_all as chain_logos   # missing logos only, at start and then daily

        sched.add_job(chain_logos, "interval", hours=24, max_instances=1, coalesce=True, next_run_time=datetime.now(UTC))
        from rejo.signals.edgar import sync as signals_sync   # SEC ownership filings and 8-K items, no model calls

        sched.add_job(signals_sync, "interval", hours=2, max_instances=1, coalesce=True, next_run_time=datetime.now(UTC))
        sched.start()
        await run_once(steps)
        await asyncio.Event().wait()

    asyncio.run(forever())


if __name__ == "__main__":
    main()

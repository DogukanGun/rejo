"""The harness worker, run as a loop inside the realtime service (on the server, so it keeps going when no one is
logged in). Each tick: re-queue stale jobs, queue new transcripts, then take a few jobs and run them under the daily cap."""

from __future__ import annotations

import asyncio
import logging

from rejo import llm
from rejo.config import settings
from rejo.harness import budget, jobs, transcripts
from rejo.harness.verify import verify_claim

log = logging.getLogger("rejo.harness")
KINDS = ["verify_claim", "fetch_transcript"]
IDLE_S = 30


async def handle(job) -> None:
    try:
        if job.kind == "verify_claim":
            async def cp(state: dict) -> None:
                await jobs.checkpoint(job.id, state)

            res = await verify_claim(job.payload["claim_id"], job_id=job.id, state=job.checkpoint or None, checkpoint=cp)
            summary = {k: res.get(k) for k in ("verdict", "verification_id", "reused", "open_question", "stopped", "error")}
            await jobs.complete(job.id, summary, usd=res.get("usd") or 0.0)
        elif job.kind == "fetch_transcript":
            await jobs.complete(job.id, await transcripts.fetch_for(job.payload["item_id"]))
        else:
            await jobs.fail(job.id, f"unknown kind {job.kind}", transient=False)
    except llm.BudgetExceeded as exc:
        await jobs.defer(job.id, 60, str(exc))  # tomorrow's budget picks it up; the attempt does not count
    except llm.LLMError as exc:
        log.info("job %s: %s", job.id, exc)
        await jobs.fail(job.id, str(exc))
    except Exception as exc:  # a bug in one job must not stop the worker
        log.exception("job %s failed", job.id)
        await jobs.fail(job.id, f"{type(exc).__name__}: {exc}")


async def tick() -> dict:
    s = settings()
    await jobs.reap()
    out: dict = {"transcripts_queued": await transcripts.enqueue_new()}
    if not s.verify_enabled or not llm.available():
        return {**out, "skipped": "disabled"}
    if await budget.daily_left() <= 0:
        return {**out, "budget": "spent"}
    batch = await jobs.claim(KINDS, n=s.verify_concurrency)
    await asyncio.gather(*(handle(j) for j in batch))
    return {**out, "ran": len(batch)}


async def run_forever() -> None:
    await asyncio.sleep(45)
    while True:
        try:
            res = await tick()
            if res.get("ran"):
                log.info("harness: %s", res)
                continue
        except Exception:
            log.exception("harness tick failed")
        await asyncio.sleep(IDLE_S)

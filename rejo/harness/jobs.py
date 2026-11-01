"""The persistent job queue. Postgres is the orchestrator, so a killed worker loses nothing: a job's lock goes stale,
the reaper re-queues it, and the next attempt starts from its last checkpoint."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Job, session

log = logging.getLogger("rejo.harness")
STALE_LOCK = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def enqueue(kind: str, key: str, payload: dict, *, priority: int = 0, max_attempts: int = 3) -> int | None:
    """Queue a job once. The same key again is a no-op (returns None) unless that job is dead and is being retried."""
    async with session() as s:
        res = await s.execute(insert(Job).values(kind=kind, key=key, payload=payload, priority=priority,
                                                 max_attempts=max_attempts)
                              .on_conflict_do_nothing(index_elements=[Job.key]).returning(Job.id))
        row = res.first()
        await s.commit()
    return row[0] if row else None


async def claim(kinds: list[str], n: int = 1) -> list[Job]:
    """Take up to n runnable jobs, highest priority first. SKIP LOCKED: concurrent workers never take the same job."""
    async with session() as s:
        ids = (await s.execute(text(
            "UPDATE jobs SET status='running', locked_at=now(), attempts=attempts+1 WHERE id IN ("
            " SELECT id FROM jobs WHERE status='queued' AND kind = ANY(:kinds) AND run_after <= now()"
            " ORDER BY priority DESC, id LIMIT :n FOR UPDATE SKIP LOCKED) RETURNING id"),
            {"kinds": kinds, "n": n})).scalars().all()
        await s.commit()
        if not ids:
            return []
        jobs = (await s.scalars(select(Job).where(Job.id.in_(ids)).order_by(Job.priority.desc(), Job.id))).all()
        s.expunge_all()
        return list(jobs)


async def checkpoint(job_id: int, state: dict) -> None:
    async with session() as s:
        await s.execute(update(Job).where(Job.id == job_id).values(checkpoint=state, locked_at=_now()))
        await s.commit()


async def complete(job_id: int, result: dict, usd: float = 0.0) -> None:
    async with session() as s:
        await s.execute(update(Job).where(Job.id == job_id).values(
            status="done", result=result, usd=Job.usd + usd, finished_at=_now(), locked_at=None, error=None))
        await s.commit()


async def fail(job_id: int, error: str, *, transient: bool = True, usd: float = 0.0) -> str:
    """Transient errors retry with exponential backoff; permanent ones, or the last attempt, go to the dead letters."""
    async with session() as s:
        j = await s.get(Job, job_id)
        if j is None:
            return "missing"
        j.usd = (j.usd or 0) + usd
        j.error = error[:1000]
        j.locked_at = None
        if transient and j.attempts < j.max_attempts:
            j.status = "queued"
            j.run_after = _now() + timedelta(minutes=2 ** j.attempts)
        else:
            j.status = "dead"
            j.finished_at = _now()
        await s.commit()
        return j.status


async def defer(job_id: int, minutes: int, reason: str) -> None:
    """Put a job back without counting the attempt (e.g. the daily budget is spent)."""
    async with session() as s:
        await s.execute(update(Job).where(Job.id == job_id).values(
            status="queued", attempts=Job.attempts - 1, locked_at=None, error=reason[:300],
            run_after=_now() + timedelta(minutes=minutes)))
        await s.commit()


async def reap() -> int:
    """Running jobs whose lock is older than STALE_LOCK belong to a dead worker: queue them again."""
    async with session() as s:
        res = await s.execute(update(Job).where(Job.status == "running", Job.locked_at < _now() - STALE_LOCK)
                              .values(status="queued", locked_at=None).returning(Job.id))
        n = len(res.all())
        await s.commit()
    if n:
        log.info("reaped %d stale jobs", n)
    return n


async def stats() -> dict:
    async with session() as s:
        rows = (await s.execute(text("SELECT kind, status, count(*), coalesce(sum(usd),0) FROM jobs GROUP BY 1, 2"))).all()
    return {f"{k}:{st}": {"n": n, "usd": round(float(u), 4)} for k, st, n, u in rows}

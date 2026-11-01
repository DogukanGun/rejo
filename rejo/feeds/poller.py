"""Poll every source when it is due (sources.next_fetch_at), many at a time, through the same fetchers and store as
the hourly worker. Claiming uses SKIP LOCKED plus a lease, so a second poller (or a restart mid-fetch) never fetches
the same source twice."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import timedelta

from sqlalchemy import or_, select, update

from rejo.config import settings
from rejo.db import Source, session
from rejo.feeds.cadence import base_interval
from rejo.fetchers.base import http_client, utcnow
from rejo.store.ingest import fetch_source, fetchable

log = logging.getLogger(__name__)

TICK = 15
BATCH = 40
LEASE = timedelta(minutes=10)


async def spread() -> int:
    """First start: give never-scheduled sources a random first slot inside their interval, not all at once."""
    now = utcnow()
    async with session() as s:
        rows = (await s.scalars(select(Source).where(Source.enabled.is_(True), Source.next_fetch_at.is_(None),
                                                     Source.channel != "X"))).all()
        for x in rows:
            x.next_fetch_at = now + timedelta(seconds=random.uniform(0, min(base_interval(x), 1800)))
        await s.commit()
    return len(rows)


async def claim(limit: int = BATCH) -> list[Source]:
    now = utcnow()
    async with session() as s:
        rows = (await s.scalars(
            select(Source).where(Source.enabled.is_(True), Source.channel != "X",
                                 or_(Source.next_fetch_at.is_(None), Source.next_fetch_at <= now))
            .order_by(Source.next_fetch_at.asc().nulls_first()).limit(limit * 2)
            .with_for_update(skip_locked=True))).all()
        rows = [x for x in rows if fetchable(x)][:limit]
        if rows:   # lease: if this process dies mid-fetch, the source comes back in 10 minutes
            await s.execute(update(Source).where(Source.id.in_([x.id for x in rows])).values(next_fetch_at=now + LEASE))
        await s.commit()
    return rows


async def run(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    log.info("poller: spread %s new sources", await spread())
    sem = asyncio.Semaphore(settings().fetch_concurrency)
    inflight: set[asyncio.Task] = set()
    async with http_client() as client:
        async def one(src: Source) -> None:
            async with sem:
                try:
                    r = await asyncio.wait_for(fetch_source(client, src), timeout=300)
                    if r.n_new:
                        log.info("poll %s: %s new", src.id, r.n_new)
                except TimeoutError:
                    log.warning("poll timeout: %s", src.id)
                except Exception:
                    log.exception("poll crashed: %s", src.id)

        while not stop.is_set():
            room = BATCH - len(inflight)
            if room > 0:
                for src in await claim(room):
                    t = asyncio.create_task(one(src))
                    inflight.add(t)
                    t.add_done_callback(inflight.discard)
            try:
                await asyncio.wait_for(stop.wait(), timeout=TICK)
            except TimeoutError:
                pass

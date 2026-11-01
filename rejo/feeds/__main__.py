"""uv run python -m rejo.feeds              # run everything: poller, WebSub renewals, Bluesky stream
   uv run python -m rejo.feeds seed         # add the free live sources (SEC latest filings)
   uv run python -m rejo.feeds websub       # subscribe/renew WebSub once and exit
   uv run python -m rejo.feeds status       # poll intervals, 304 rate, streams"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import timedelta

from sqlalchemy import func, select

from rejo.config import settings
from rejo.db import FetchRun, Source, session
from rejo.fetchers.base import utcnow

log = logging.getLogger("rejo.feeds")

SEEDS = [
    {"id": "sec-current", "name": "SEC EDGAR — latest filings (covered companies)", "channel": "Filings & IR", "tier": "A",
     "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent",
     "targets": [{"method": "edgar_current", "endpoint": None, "params": {}}]},
]


async def seed() -> dict:
    n = 0
    async with session() as s:
        for x in SEEDS:
            if await s.get(Source, x["id"]):
                continue
            s.add(Source(id=x["id"], name=x["name"], channel=x["channel"], tier=x["tier"], url=x["url"], kind="feed",
                         access_method=x["targets"][0]["method"], resolve_status="resolved", resolved_at=utcnow(),
                         params={"targets": x["targets"]}, enabled=True, poll_seconds=60))
            n += 1
        await s.commit()
    return {"added": n}


async def status() -> dict:
    since = utcnow() - timedelta(hours=24)
    async with session() as s:
        runs = dict((await s.execute(select(FetchRun.status, func.count()).where(FetchRun.started_at >= since)
                                     .group_by(FetchRun.status))).all())
        buckets = (await s.execute(select(Source.poll_seconds, func.count()).where(Source.enabled.is_(True),
                                   Source.poll_seconds.is_not(None)).group_by(Source.poll_seconds))).all()
        streams = {x.id: x.feed_state for x in (await s.scalars(select(Source).where(Source.channel == "Streams"))).all()}
        hubs = await s.scalar(select(func.count()).select_from(Source).where(Source.feed_state["websub"]["hub"].is_not(None)))
        active = await s.scalar(select(func.count()).select_from(Source).where(
            Source.feed_state["websub"]["active"].as_boolean().is_(True)))
    dist: dict[str, int] = {}
    for sec, n in buckets:
        k = "≤2 min" if sec <= 120 else "≤15 min" if sec <= 900 else "≤1 h" if sec <= 3600 else "> 1 h"
        dist[k] = dist.get(k, 0) + n
    total = sum(runs.values()) or 1
    return {"runs_24h": runs, "not_modified_share": round(runs.get("not_modified", 0) / total, 3), "intervals": dist,
            "websub": {"feeds_with_hub": hubs, "subscribed": active}, "streams": streams}


async def every(seconds: int, fn, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await fn()
        except Exception:
            log.exception("%s failed", getattr(fn, "__name__", fn))
        try:
            await asyncio.wait_for(stop.wait(), timeout=seconds)
        except TimeoutError:
            pass


async def run() -> None:
    from rejo.feeds import heartbeat, poller, websub
    from rejo.stream import bluesky

    s = settings()
    stop = asyncio.Event()
    await seed()

    async def beat() -> None:
        await heartbeat.beat("poller", "connected")

    tasks = [poller.run(stop), every(60, beat, stop)]
    if websub.enabled():
        tasks.append(every(1800, websub.renew_due, stop))
    else:
        log.info("websub off: set WEBSUB_SECRET and PUBLIC_HOOK_URL to receive pushes")
    if s.feeds_bluesky:
        tasks.append(bluesky.listen(stop))
    await asyncio.gather(*tasks)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        asyncio.run(run())
        return
    from rejo.feeds import websub

    fn = {"seed": seed, "websub": websub.renew_due, "status": status}.get(cmd)
    if fn is None:
        raise SystemExit(__doc__)
    print(json.dumps(asyncio.run(fn()), default=str, indent=1))


if __name__ == "__main__":
    main()

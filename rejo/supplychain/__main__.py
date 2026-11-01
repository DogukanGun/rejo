"""python -m rejo.supplychain --ticker HSY [--ticker PEP] | --tick N"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from sqlalchemy import select

from rejo.db import Entity, session
from rejo.supplychain import run


async def main(tickers: list[str], tick: int | None) -> None:
    if tick:
        print(json.dumps(await run.tick(tick), default=str))
        return
    for t in tickers:
        async with session() as s:
            eid = await s.scalar(select(Entity.id).where(Entity.ticker == t.upper()))
        print(t, json.dumps(await run.research(eid), default=str))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", action="append", default=[])
    ap.add_argument("--tick", type=int)
    a = ap.parse_args()
    asyncio.run(main(a.ticker, a.tick))

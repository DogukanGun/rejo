"""python -m rejo.quant [--missing] [--batch N]: refresh fundamentals + market snapshots for the universe.

--missing only does tickers with no stored revenue quarters yet (the first full-universe fill)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from sqlalchemy import text

from rejo.db import session
from rejo.quant.run import refresh


async def _missing() -> list[str]:
    async with session() as s:
        return [t for (t,) in (await s.execute(text("""
            SELECT e.ticker FROM entities e WHERE e.in_universe AND e.ticker IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM fundamentals f WHERE f.ticker = e.ticker AND f.metric_key = 'revenue')
            ORDER BY e.market_cap DESC NULLS LAST"""))).all()]


async def main(missing: bool, batch: int, concurrency: int) -> None:
    only = await _missing() if missing else None
    if only is not None:
        only = only[:batch]
    print(json.dumps(await refresh(only, concurrency=concurrency), default=str)[:2000])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--missing", action="store_true")
    ap.add_argument("--batch", type=int, default=10_000)
    ap.add_argument("--concurrency", type=int, default=4)
    a = ap.parse_args()
    asyncio.run(main(a.missing, a.batch, a.concurrency))

"""    uv run python -m rejo.signals ciks                         # CIKs for US names that lack one
    uv run python -m rejo.signals sync [--days 7] [--only NVDA,MSFT]
    uv run python -m rejo.signals backfill [--quarters 8] [--only ...]
    uv run python -m rejo.signals study"""

from __future__ import annotations

import argparse
import asyncio
import logging


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ciks", "sync", "backfill", "study"])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--quarters", type=int, default=8)
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    only = a.only.split(",") if a.only else None
    from rejo.signals import backfill, edgar, study

    if a.cmd == "ciks":
        print(await edgar.backfill_ciks(), "CIKs added")
    elif a.cmd == "sync":
        print(await edgar.sync(a.days, only))
    elif a.cmd == "backfill":
        print(await backfill.run(a.quarters, only))
    else:
        for r in await study.run():
            print(f"{r['kind']:<15} {r['group']:<6} {r['days']:>3}d  n={r['n']:<5} mean {r['mean']:+.2%}  median {r['median']:+.2%}  "
                  f"hit {r['hit']:.0%}  t={r['t']:+.2f}")


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
asyncio.run(main())

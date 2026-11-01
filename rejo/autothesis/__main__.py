"""uv run python -m rejo.autothesis [candidates|tick|backfill --n 10 --cutoffs 8,6]"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from rejo.autothesis import backfill, readiness, run


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="rejo.autothesis")
    ap.add_argument("cmd", choices=["candidates", "tick", "backfill"])
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--cutoffs", default="8,6", help="days back, comma separated")
    ap.add_argument("--max-new", type=int, default=None)
    a = ap.parse_args()
    if a.cmd == "candidates":
        for t in asyncio.run(readiness.topics())[:40]:
            print(f"{t.state:<9} {t.score:>8.1f}  {t.label[:50]:<50} {t.reason}")
    elif a.cmd == "tick":
        print(json.dumps(asyncio.run(run.tick(max_new=a.max_new)), indent=1, default=str))
    else:
        cut = tuple(int(x) for x in a.cutoffs.split(","))
        print(json.dumps(asyncio.run(backfill.run(n=a.n, cutoffs_days=cut)), indent=1, default=str))


if __name__ == "__main__":
    main()

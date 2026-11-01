"""uv run python -m rejo.universe [build|enrich|logos|source-logos|peers|prices|all|holdings [folder] [--dry]]"""

from __future__ import annotations

import asyncio
import json
import logging
import sys

from rejo.universe import build, logos, prices


async def main(cmd: str) -> dict:
    if cmd == "build":
        return await build.build()
    if cmd == "enrich":
        return await build.enrich()
    if cmd == "logos":
        return await logos.run("entity")
    if cmd == "source-logos":
        return await logos.run("source")
    if cmd == "peers":
        return await build.peers()
    if cmd == "prices":
        return await prices.refresh("1y")
    if cmd == "holdings":   # companies held by prospect funds (marketing/prospects/holdings/*.json)
        from rejo.universe import holdings

        args = [a for a in sys.argv[2:] if not a.startswith("--")]
        return await holdings.add(args[0] if args else "marketing/prospects/holdings", dry="--dry" in sys.argv)
    if cmd == "all":
        return {k: await main(k) for k in ("build", "enrich", "logos", "peers", "prices")}
    raise SystemExit(__doc__)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    print(json.dumps(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "")), indent=1, default=str))

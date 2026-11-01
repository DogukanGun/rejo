"""uv run python -m rejo.thesis [backfill-evidence]"""

import asyncio
import json
import sys


async def main() -> dict:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "backfill-evidence":   # list the claims each older thesis searched (body.evidence_ids)
        from rejo.thesis.build import backfill_evidence
        return await backfill_evidence()
    raise SystemExit(__doc__)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), default=str))

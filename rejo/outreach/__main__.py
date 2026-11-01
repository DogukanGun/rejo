"""python -m rejo.outreach bundle > reach.json      (on your machine: reads marketing/)
python -m rejo.outreach import reach.json|-       (upsert into the database; '-' reads stdin)"""

import asyncio
import json
import sys

from rejo.outreach import importer


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "bundle":
        json.dump(importer.bundle(), sys.stdout, ensure_ascii=False)
    elif cmd == "import":
        src = sys.argv[2] if len(sys.argv) > 2 else "-"
        rows = json.load(sys.stdin if src == "-" else open(src))
        print(json.dumps(asyncio.run(importer.load(rows))))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

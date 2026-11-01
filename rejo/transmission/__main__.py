"""python -m rejo.transmission [tick|daily|calibrate]"""

import asyncio
import json
import sys

from rejo.transmission import run

if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "tick"
    fn = {"tick": run.tick, "daily": run.daily, "calibrate": run.weekly}[what]
    print(json.dumps(asyncio.run(fn()), default=str))

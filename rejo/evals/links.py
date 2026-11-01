"""Supply-link precision against hand labels (`labels` with target 'link', drawn from /admin/labels).

A label SUPPORTED means the cited source really states this relationship; anything else means it does not (or not as
stated). Precision is reported overall and per disclosure type and status, with Wilson intervals.

    uv run python -m rejo.evals links
"""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import text

from rejo.db import session
from rejo.evals.verify import wilson


async def run() -> dict:
    async with session() as s:
        rows = (await s.execute(text("""SELECT r.disclosure, r.status, l.verdict FROM labels l
            JOIN supply_relations r ON r.id = l.link_id WHERE l.target = 'link' AND l.verdict IS NOT NULL"""))).all()
    by: dict[str, list[int]] = {}
    for disc, status, verdict in rows:
        for key in ("all", f"disclosure:{disc}", f"status:{status}"):
            a = by.setdefault(key, [0, 0])
            a[0] += verdict == "SUPPORTED"
            a[1] += 1
    return {k: {"precision": wilson(ok, n), "n": n} for k, (ok, n) in sorted(by.items())}


def main() -> dict:
    res = asyncio.run(run())
    print(json.dumps(res, indent=1))
    return res

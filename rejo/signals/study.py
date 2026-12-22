"""Does a signal kind predict anything? Return versus sector from the first trading day AFTER the filing day
(many filings arrive after the close), per kind and severity. A kind earns a direction or a score only from this.

Caveats that stay true whatever the numbers: overlapping windows are not independent, the universe is today's
(survivors), and nothing here includes trading costs."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

import numpy as np
from sqlalchemy import text

from rejo.db import session
from rejo.transmission import returns

HORIZONS = (5, 20, 60)


async def run() -> list[dict]:
    p = await returns.load()
    async with session() as s:
        rows = (await s.execute(text("""SELECT g.kind, g.severity, g.day, e.ticker FROM company_signals g
            JOIN entities e ON e.id = g.entity_id WHERE e.ticker IS NOT NULL"""))).all()
    by: dict[tuple, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for kind, sev, day, tk in rows:
        for h in HORIZONS:
            w = p.window(tk, day + timedelta(days=1), h)
            if w is not None:
                for k in ((kind, "all"), (kind, f"sev {sev}")):
                    by[k][h].append(w)
    out = []
    for (kind, grp), hs in sorted(by.items()):
        for h in HORIZONS:
            x = np.array(hs[h])
            if len(x) < 2:
                continue
            se = x.std(ddof=1) / np.sqrt(len(x))
            out.append({"kind": kind, "group": grp, "days": h, "n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
                        "hit": float((x > 0).mean()), "t": float(x.mean() / se) if se else 0.0})
    return out

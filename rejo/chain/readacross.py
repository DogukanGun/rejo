"""Read-across on the chain map: an event at one node (an oracle outage, a depeg, an exploit, an unlock) reaches every
node that depends on it, directly or through one more hop. Each reached node comes with its path and the sources of
every edge on it, so the claim can be checked."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select

from rejo.db import ChainEdge, ChainNode, session

# How strongly trouble at the dependency reaches the dependent, by edge kind.
WEIGHT = {"issuer": 1.0, "stake": 0.9, "oracle": 0.85, "collateral": 0.8, "bridge": 0.8, "venue": 0.5, "integrates": 0.5,
          "built_on": 0.6}
EVENTS = {"outage": "an outage or halt", "depeg": "a depeg", "exploit": "an exploit", "unlock": "a large token unlock",
          "governance": "a governance change"}


async def reach(node_id: str, depth: int = 2, floor: float = 0.3) -> list[dict]:
    async with session() as s:
        nodes = {n.id: n for n in (await s.scalars(select(ChainNode))).all()}
        edges = (await s.scalars(select(ChainEdge))).all()
    if node_id not in nodes:
        raise KeyError(node_id)
    dependents = defaultdict(list)   # dst -> edges whose src depends on it
    for e in edges:
        dependents[e.dst].append(e)
    best: dict[str, dict] = {}
    frontier = [(node_id, 1.0, [])]
    for _ in range(depth):
        nxt = []
        for at, strength, path in frontier:
            for e in dependents[at]:
                if e.src == node_id or any(p["src"] == e.src for p in path):
                    continue
                w = strength * WEIGHT.get(e.kind, 0.5)
                if w < floor:
                    continue
                hop = {"src": e.src, "dst": e.dst, "kind": e.kind, "quote": e.quote, "source_url": e.source_url, "verified": e.verified,
                       "exposure_usd": e.exposure_usd}
                if e.src not in best or best[e.src]["strength"] < w:
                    n = nodes[e.src]
                    best[e.src] = {"id": n.id, "name": n.name, "kind": n.kind, "symbol": n.symbol, "tradable": bool(n.aurora_asset),
                                   "strength": round(w, 2), "hops": len(path) + 1, "path": [*path, hop]}
                nxt.append((e.src, w, [*path, hop]))
        frontier = nxt
    return sorted(best.values(), key=lambda r: (-r["strength"], r["hops"], r["name"]))

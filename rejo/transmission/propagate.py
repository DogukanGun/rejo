"""Paths from an event's company to every listed company within three hops, and the exposure each path carries.

The link class of a target is named from the source's point of view along the strongest path, e.g. 'supplier' (the
target supplies the source), 'customer', 'peer', 'supplier.supplier', 'customer.peer'. The calibration measures, for each
class, how much of the source's move reaches the target and when; no direction is assumed here."""

from __future__ import annotations

from dataclasses import dataclass, field

from rejo.transmission.graph import Graph

HOP_DECAY = 0.6
MAX_HOPS = 3
MIN_EXPOSURE = 0.04
MAX_FANOUT = 400   # a node with more links than this is a hub (e.g. a mega-retailer): it relays only its 400 strongest


@dataclass
class Path:
    nodes: list[int]
    roles: list[str]
    weight: float
    edges: list = field(default_factory=list)

    @property
    def link_class(self) -> str:
        return ".".join(r if r in ("supplier", "customer") else "peer" for r in self.roles)


def paths_from(g: Graph, source: int, max_hops: int = MAX_HOPS) -> dict[int, list[Path]]:
    """target (listed, not the source) -> its strongest paths (best first, at most 3)."""
    out: dict[int, list[Path]] = {}
    frontier = [Path([source], [], 1.0)]
    for hop in range(1, max_hops + 1):
        nxt = []
        for p in frontier:
            last = p.nodes[-1]
            nb = sorted(g.neighbours(last), key=lambda x: -x[2].weight)[:MAX_FANOUT]
            for other, role, e in nb:
                if other in p.nodes:
                    continue
                if hop > 1 and role == "peer" and p.roles[-1] == "peer":
                    continue  # peer-of-peer is just the sector
                w = p.weight * e.weight * (HOP_DECAY if hop > 1 else 1.0)
                if w < MIN_EXPOSURE:
                    continue
                q = Path(p.nodes + [other], p.roles + [role], w, p.edges + [e])
                nxt.append(q)
                if other in g.listed and other != source:
                    lst = out.setdefault(other, [])
                    lst.append(q)
        # keep the frontier bounded: strongest partial paths only
        frontier = sorted(nxt, key=lambda x: -x.weight)[:4000]
    for t in out:
        out[t] = sorted(out[t], key=lambda x: -x.weight)[:3]
    return out


def exposure(paths: list[Path]) -> float:
    """Combined exposure of a target: strongest path plus a diminishing share of the others (capped at 1)."""
    ws = sorted((p.weight for p in paths), reverse=True)
    return min(1.0, ws[0] + 0.5 * sum(ws[1:3])) if ws else 0.0


def describe(g: Graph, p: Path) -> dict:
    """A path with names, roles and the receipt behind each hop, for the UI."""
    hops = []
    for i, e in enumerate(p.edges):
        a, b = p.nodes[i], p.nodes[i + 1]
        hops.append({"from": a, "from_name": g.names.get(a), "to": b, "to_name": g.names.get(b), "role": p.roles[i],
                     "listed": b in g.listed, "ticker": g.listed.get(b), "weight": e.weight, "origin": e.origin,
                     "specific": e.specific, "receipt": e.receipt})
    return {"class": p.link_class, "weight": round(p.weight, 3), "hops": hops,
            "relay": any(n not in g.listed for n in p.nodes[1:-1])}

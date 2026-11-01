"""The transmission graph: every economic link we know, weighted by how much one company depends on the other, with
the receipt behind it. Private and foreign suppliers stay in as relay nodes, so second- and third-hop paths between
listed companies run through them (A buys from private P, P also supplies B).

Edge weight (0..1) combines: who said it (seed / filing / verified research > extracted > model-proposed), a stated
share when a filing gives one, importance (sole / major / minor), and input specificity (specialised inputs transmit
shocks, commodity inputs barely do: Barrot & Sauvagnat 2016)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import text

from rejo.db import session

BASE = {"seed": 0.8, "research": 0.6, "filing": 0.75, "extracted": 0.5, "proposed": 0.25, "sector": 0.3, "co_mention": 0.2}
SPECIFIC = {"Components & parts", "Co-manufacturing", "Equipment & technology", "Licensing & IP"}
COMMODITY = {"Raw materials & ingredients", "Packaging", "Logistics & distribution", "Energy & utilities", "Services & marketing"}


@dataclass
class Edge:
    src: int                 # for 'supply': the supplier; otherwise one end
    dst: int                 # for 'supply': the buyer
    kind: str                # supply | peer | partner
    weight: float
    origin: str
    specific: bool | None = None
    receipt: dict = field(default_factory=dict)   # {url, quote} or {note}


@dataclass
class Graph:
    edges: dict[tuple[int, int, str], Edge]
    adj: dict[int, list[tuple[int, str, Edge]]]   # node -> [(other, role of other relative to node, edge)]
    listed: dict[int, str]                         # entity id -> ticker (universe companies we can price)
    names: dict[int, str]

    def neighbours(self, n: int):
        return self.adj.get(n, ())


def weight(origin: str, share: float | None, importance: str | None, category: str | None, status: str | None) -> tuple[float, bool | None]:
    w = BASE.get(origin, 0.3)
    if status == "cited":
        w *= 0.6
    if share:
        w = max(w, min(1.0, 0.4 + share * 3))
    w *= {"sole": 1.5, "major": 1.25, "minor": 0.7}.get(importance or "", 1.0)
    spec = True if category in SPECIFIC else False if category in COMMODITY else None
    if spec is True:
        w *= 1.15
    elif spec is False:
        w *= 0.75
    return min(1.0, round(w, 3)), spec


async def load(include_proposed: bool = True, disclosed_only: bool = False) -> Graph:
    """disclosed_only: only links a party or a third party actually stated, confirmed on the page (no inferred links,
    no unconfirmed receipts). Disputed links are always left out."""
    edges: dict[tuple[int, int, str], Edge] = {}

    def put(e: Edge) -> None:
        k = (e.src, e.dst, e.kind) if e.kind == "supply" else (min(e.src, e.dst), max(e.src, e.dst), e.kind)
        if k not in edges or e.weight > edges[k].weight:
            edges[k] = e

    async with session() as s:
        for src, dst, kind, w, origin, note, disc, checked in (await s.execute(text("""
                SELECT src, dst, kind, weight, origin, note, disclosure, last_verified FROM entity_links
                WHERE src <> dst AND NOT disputed"""))).all():
            if origin == "proposed" and not include_proposed:
                continue
            if disclosed_only and (disc or "inferred") in ("inferred", "curated"):
                continue
            k = {"supplier_of": "supply", "competitor_of": "peer", "peer": "peer", "partner_of": "partner"}.get(kind)
            if not k:
                continue
            base = BASE.get(origin, 0.3) * (0.8 if k == "peer" else 1.0)
            put(Edge(src, dst, k, round(min(1.0, base * (0.5 + (w or 0.5))), 3), origin,
                     receipt={"note": note or "", "disclosure": disc or "inferred", "link": f"e{src}-{dst}",
                              "last_verified": checked.isoformat() if checked else None}))
        for rid, sup, buy, rel, cat, what, imp, share, status, ev, disc, checked, sdate in (await s.execute(text("""
                SELECT id, supplier_id, buyer_id, relation, category, what, importance, share, status,
                       (SELECT e FROM jsonb_array_elements(evidence) e ORDER BY (e->>'verified')::boolean DESC NULLS LAST LIMIT 1),
                       disclosure, last_verified, source_date
                FROM supply_relations WHERE status IN ('verified','cited') AND supplier_id <> buyer_id"""))).all():
            if disclosed_only and status != "verified":
                continue
            origin = "filing" if (ev or {}).get("source_kind") == "filing" else "research"
            w, spec = weight(origin, share, imp, cat, status)
            put(Edge(sup, buy, "supply", w, origin, spec,
                     {"url": (ev or {}).get("url"), "quote": ((ev or {}).get("quote") or "")[:240], "what": what, "category": cat,
                      "disclosure": disc, "status": status, "link": f"s{rid}", "source_kind": (ev or {}).get("source_kind"),
                      "last_verified": checked.isoformat() if checked else None,
                      "source_date": sdate.isoformat() if sdate else None}))
        listed = dict((await s.execute(text("SELECT id, ticker FROM entities WHERE in_universe AND ticker IS NOT NULL"))).all())
        ids = {n for k in edges for n in k[:2]}
        names = dict((await s.execute(text("SELECT id, name FROM entities WHERE id = ANY(:i)"), {"i": list(ids)})).all())
    adj: dict[int, list] = defaultdict(list)
    for (a, b, kind), e in edges.items():
        if kind == "supply":
            adj[e.src].append((e.dst, "customer", e))   # from the supplier, the other end is its customer
            adj[e.dst].append((e.src, "supplier", e))
        else:
            adj[a].append((b, kind, e))
            adj[b].append((a, kind, e))
    return Graph(edges, adj, listed, names)

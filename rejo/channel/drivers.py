"""Who can tell us about a company's next quarter before it reports: its customers (their capex and revenue),
its suppliers (their revenue) and its sector peers (their revenue), read off the link graph."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import text

from rejo.channel.model import cal_quarter

PEERS_MAX = 8
RESTATED_AFTER = 75   # days after period end: a later 'filed' date is a restatement in a later filing
FIRST_SEEN = 60       # ...so the reading was first public about this many days after period end


@dataclass(frozen=True)
class Driver:
    entity_id: int
    ticker: str
    name: str
    metric: str          # revenue | capex
    relation: str        # customer | supplier | peer
    origin: str          # seed | extracted | sector | co_mention | proposed
    note: str = ""

    @property
    def key(self) -> str:
        return f"{self.ticker}:{self.metric}"

    @property
    def label(self) -> str:
        what = {"capex": "capex", "revenue": "revenue"}[self.metric]
        return f"{self.name} {what} ({self.relation})"


def available(period_end: date, filed: date | None) -> date:
    """When a quarterly reading first became public. Older quarters carry the date of the latest filing that
    restated them (a year-later comparative), which would leak; those are dated at period end + 60 days."""
    if filed is None or (filed - period_end).days > RESTATED_AFTER:
        return period_end + timedelta(days=FIRST_SEEN)
    return filed


async def levels(s, tickers: list[str], metric: str) -> dict[str, dict[str, tuple[float, date]]]:
    """ticker -> calendar quarter -> (value, first-public date) for one metric."""
    out: dict[str, dict[str, tuple[float, date]]] = {}
    rows = (await s.execute(text("""
        SELECT ticker, period_end, value, filed FROM fundamentals
        WHERE metric_key = :m AND period = 'Q' AND ticker = ANY(:t) ORDER BY ticker, period_end"""),
        {"m": metric, "t": tickers})).all()
    for tk, end, v, filed in rows:
        out.setdefault(tk, {})[cal_quarter(end)] = (float(v), available(end, filed))
    return out


async def candidates(s, eid: int) -> list[Driver]:
    """Customers (capex + revenue), suppliers (revenue) and up to PEERS_MAX sector peers (revenue)."""
    rows = (await s.execute(text("""
        SELECT l.src, l.dst, l.kind, l.origin, l.note, l.weight, e.id oid, e.ticker, e.name, e.market_cap
        FROM entity_links l JOIN entities e ON e.id = CASE WHEN l.src = :e THEN l.dst ELSE l.src END
        WHERE (l.src = :e OR l.dst = :e) AND e.ticker IS NOT NULL AND e.id <> :e
        ORDER BY l.weight DESC NULLS LAST, e.market_cap DESC NULLS LAST"""), {"e": eid})).mappings().all()
    out: list[Driver] = []
    seen: set[str] = set()
    peers = 0

    def add(d: Driver) -> None:
        if d.key not in seen:
            seen.add(d.key)
            out.append(d)

    for r in rows:
        if r["kind"] == "supplier_of" and r["src"] == eid:      # we supply them: they are a customer
            add(Driver(r["oid"], r["ticker"], r["name"], "capex", "customer", r["origin"], r["note"] or ""))
            add(Driver(r["oid"], r["ticker"], r["name"], "revenue", "customer", r["origin"], r["note"] or ""))
        elif r["kind"] == "supplier_of":                          # they supply us
            add(Driver(r["oid"], r["ticker"], r["name"], "revenue", "supplier", r["origin"], r["note"] or ""))
    for r in rows:
        if r["kind"] in ("competitor_of", "peer", "partner_of") and peers < PEERS_MAX:
            before = len(out)
            add(Driver(r["oid"], r["ticker"], r["name"], "revenue", "peer", r["origin"], r["note"] or ""))
            peers += len(out) > before
    return out

"""Relationship quality: who stated a link, in what kind of document, and when we last saw it stated.

  direct       the buyer's own filing, site or supplier list names the supplier
  reverse      the supplier's own document names the customer
  third_party  press, customs records, news, analysts
  inferred     nobody stated it: model proposals, co-mentions, sector peers, graph hops (never a contract)
  curated      rejo's hand-written seed links

A relationship graph is a map of stated dependencies, not a measure of financial loss under a shock."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from rejo.harness.origin import domain

RANK = {"direct": 4, "reverse": 3, "third_party": 2, "curated": 1, "inferred": 0}
STALE_DAYS = 180
LINK_ORIGIN = {"proposed": "inferred", "co_mention": "inferred", "sector": "inferred", "seed": "curated",
               "extracted": "third_party", "research": None}
_CIK = re.compile(r"/edgar/data/0*(\d+)/", re.I)


@dataclass
class Party:
    id: int
    domain: str | None = None
    cik: str | None = None


def doc_owner(ev: dict, buyer: Party, supplier: Party, found_for: int | None = None) -> int | None:
    """Whose own document is this receipt? None when it belongs to neither party."""
    url = ev.get("url") or ""
    if m := _CIK.search(url):
        cik = m.group(1)
        for p in (buyer, supplier):
            if p.cik and str(int(p.cik)) == cik:
                return p.id
    d = domain(url) if url.startswith("http") else ""
    for p in (buyer, supplier):
        if p.domain and d and d == domain(f"https://{p.domain}"):
            return p.id
    # The researched company's annual report / supplier list is its own document even when hosted elsewhere.
    if found_for and ev.get("source_kind") in ("filing", "supplier_list") and "sec.gov" in url:
        return found_for
    return None


def disclosure_of(owner: int | None, buyer: Party, supplier: Party) -> str:
    if owner == buyer.id:
        return "direct"
    if owner == supplier.id:
        return "reverse"
    return "third_party"


def classify(evidence: list[dict], buyer: Party, supplier: Party, found_for: int | None = None) -> tuple[str, int | None, list[dict]]:
    """Label every receipt and return the relation's best (disclosure, disclosed_by). Unconfirmed receipts count only
    when nothing better exists."""
    best, by = None, None
    out = []
    for ev in evidence:
        owner = ev.get("doc_owner") if "doc_owner" in ev else doc_owner(ev, buyer, supplier, ev.get("found_for") or found_for)
        disc = disclosure_of(owner, buyer, supplier)
        ev = {**ev, "doc_owner": owner, "disclosure": disc}
        out.append(ev)
        if not (ev.get("verified") or ev.get("cited")) and best is not None:
            continue
        if best is None or RANK[disc] > RANK[best]:
            best, by = disc, owner
    return best or "third_party", by, out


def stale(last_verified: datetime | None, now: datetime | None = None) -> bool:
    if last_verified is None:
        return True
    return (now or datetime.now(timezone.utc)) - last_verified > timedelta(days=STALE_DAYS)


def label(disclosure: str | None, status: str | None = None) -> str:
    """Plain-English label for the UI and exports."""
    return {"direct": "Disclosed by the buyer", "reverse": "Disclosed by the supplier",
            "third_party": "Reported by a third party", "inferred": "Inferred, not a stated relationship",
            "curated": "Curated by rejo"}.get(disclosure or "", "Unlabelled") + (
        " (receipt not confirmed on the page)" if status in ("cited", "unverified") and disclosure != "inferred" else "")


async def retire_placeholders() -> int:
    """Supply relations whose 'supplier' is a stand-in ("third parties", "Unnamed raw material suppliers") are not
    relationships: mark them invalid (kept for the record, out of every graph view) and drop their mirrored links."""
    from sqlalchemy import text

    from rejo.db import session
    from rejo.supplychain.run import _bad_name

    async with session() as s:
        rows = (await s.execute(text("""SELECT r.id, r.supplier_id, r.buyer_id, e.name FROM supply_relations r
            JOIN entities e ON e.id = r.supplier_id WHERE r.status <> 'invalid'"""))).all()
        bad = [(rid, sid, bid) for rid, sid, bid, name in rows if _bad_name(name)]
        for rid, sid, bid in bad:
            await s.execute(text("UPDATE supply_relations SET status = 'invalid' WHERE id = :i"), {"i": rid})
            await s.execute(text("DELETE FROM entity_links WHERE src = :s AND dst = :b AND origin = 'research'"), {"s": sid, "b": bid})
        await s.commit()
    return len(bad)

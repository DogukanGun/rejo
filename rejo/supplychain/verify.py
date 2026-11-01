"""Receipt verification for researched relations (code only). A relation is verified when the cited page, fetched by
us, names the supplier near the buyer or near a supply term. The model's quote is never trusted on its own."""

from __future__ import annotations

import re

from rejo.evidence.entities import normalise

SUPPLY = re.compile(r"\b(suppl\w*|vendor|sourc\w+|purchas\w+|procure\w*|contract\w*|co-?pack\w*|co-?manufactur\w+|"
                    r"bottl\w+|manufactur\w+ for|partner\w*|agreement|distribut\w+|customer|provid\w+|deliver\w+|"
                    r"shipment|consignee|shipper|award\w*|select\w+)\b", re.I)
WINDOW = 400


def _variants(name: str) -> list[str]:
    """The ways a company name shows up on a page: as written, without legal suffix, first two words."""
    n = name.strip()
    base = re.sub(r"^the\s+", "", normalise(n))
    out = {n.lower(), base, re.sub(r"^the\s+", "", n.lower())}
    words = base.split()
    if len(words) >= 2:
        out.add(" ".join(words[:2]))
    if len(words) >= 1 and len(words[0]) >= 6:
        out.add(words[0])
    return [v for v in out if len(v) >= 4]


def _find(text: str, variants: list[str]) -> list[int]:
    pos = []
    for v in variants:
        pos += [m.start() for m in re.finditer(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", text)]
    return sorted(pos)


def check(page: str | None, supplier: str, buyer: str, buyer_aliases: list[str] | None = None,
          own_document: bool = False) -> tuple[bool, str | None]:
    """(verified, snippet). own_document: the buyer published the page (its supplier list / sustainability report),
    so the supplier's name on it is the relation."""
    if not page:
        return False, None
    low = re.sub(r"\s+", " ", page.lower())
    sp = _find(low, _variants(supplier))
    if not sp:
        return False, None
    if own_document:
        i = sp[0]
        return True, page_snippet(low, i)
    bp = _find(low, list({*(_variants(buyer)), *((a.lower() for a in buyer_aliases) if buyer_aliases else [])}))
    for i in sp:
        near_buyer = any(abs(i - j) <= WINDOW for j in bp)
        near_term = bool(SUPPLY.search(low[max(0, i - WINDOW // 2): i + WINDOW // 2]))
        if near_buyer and near_term:
            return True, page_snippet(low, i)
    # Named on a page that is about the buyer and talks about supply, but not within the window: weak, keep unverified.
    return False, page_snippet(low, sp[0])


def page_snippet(low: str, i: int, span: int = 220) -> str:
    a, b = max(0, i - span), min(len(low), i + span)
    return ("…" if a else "") + low[a:b].strip() + ("…" if b < len(low) else "")


def own_domain(url: str, domain: str | None) -> bool:
    """A document hosted on the buyer's own site (its supplier list / sustainability data)."""
    if not domain:
        return False
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    d = domain.lower().removeprefix("www.")
    return host == d or host.endswith("." + d)

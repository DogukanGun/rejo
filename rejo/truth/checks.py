"""Truth pass over claims: numeric receipts, corroboration / contradiction, status ladder, source reliability.

Status ladder (what the UI shows on every claim):
  verified       numeric receipt ok AND (tier-A primary record OR another independent source agrees;
                 reprints of one wire story or report count once)
  single_source  receipt ok (or qualitative) but only one source says it
  contradicted   another source reports the same entity + metric + period with a different value/direction
  unverified     the number is not in the quote (never presented as fact; scored down hard)
  stale          older than 18 months (dragonfly freshness rule)
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Claim, Contradiction, Item, Source, SourceReliability, session
from rejo.truth.numeric import verify

log = logging.getLogger(__name__)

PRIMARY_CHANNELS = {"Filings & IR", "Government & market data", "Prediction markets"}
AGREE = 0.05        # within 5% -> corroborates
DISAGREE = 0.15     # more than 15% apart -> contradicts
WINDOW = 10         # days: fast-moving metrics (ARR, run-rates) legitimately differ over weeks
STALE_DAYS = 548


_QUALIFIERS = [("gross", "net"), ("input", "output"), ("expected", "actual"), ("plan", "installed"), ("target", "actual"),
               ("guidance", "reported"), ("peak", "average"), ("annual", "quarterly"), ("gaap", "non-gaap"),
               ("base", "max"), ("minimum", "maximum"), ("standard", "ultra"), ("pro", "ultra"), ("first month", "per month")]
_UNIT_FAMILIES = {"%": "pct", "percent": "pct", "pct": "pct", "bps": "bps", "usd": "money", "$": "money", "eur": "money",
                  "mw": "power", "gw": "power", "kw": "power", "twh": "energy", "gwh": "energy", "x": "mult",
                  "tokens": "tokens", "wafers": "count", "wpm": "count", "wspm": "count", "units": "count"}


def unit_family(u: str | None) -> str | None:
    t = (u or "").lower()
    for k, fam in _UNIT_FAMILIES.items():
        if k in t:
            return fam
    return t or None


_PERIOD = [("quarter", re.compile(r"\b(q[1-4]|quarter(ly)?|3q|three months)\b", re.I)),
           ("half", re.compile(r"\b(h[12]|first half|second half|half-year|six months)\b", re.I)),
           ("ytd", re.compile(r"\b(ytd|year[- ]to[- ]date|nine months|9m)\b", re.I)),
           ("annual", re.compile(r"\b(fy\d*|full[- ]year|annual(ly)?|fiscal (year|20\d\d)|20\d\d revenue)\b", re.I)),
           ("monthly", re.compile(r"\b(monthly|in (january|february|march|april|may|june|july|august|september|october|november|december))\b", re.I))]


def period_of(t: str) -> str | None:
    return next((name for name, rx in _PERIOD if rx.search(t)), None)


def comparable(a: Claim, b: Claim) -> bool:
    """Same quantity? Same unit family, same qualifiers (gross vs net...), same period, both actuals or both forecasts."""
    pa, pb = period_of(a.text), period_of(b.text)
    if pa != pb:
        return False
    if bool(_FORWARD.search(a.text)) != bool(_FORWARD.search(b.text)):
        return False
    fa, fb = unit_family(a.unit), unit_family(b.unit)
    if fa and fb and fa != fb:
        return False
    ta, tb = a.text.lower(), b.text.lower()
    for x, y in _QUALIFIERS:
        if (x in ta and y in tb and x not in tb) or (y in ta and x in tb and y not in tb):
            return False
        if (x in ta) != (x in tb) and (x in ta or x in tb) and (y in ta or y in tb):
            return False
    return True


_UNIT_SCALE = re.compile(r"(?<![a-z])(k|thousand|m|mn|mm|million|b|bn|billion|t|tn|trillion)(?![a-z])", re.I)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9,
          "t": 1e12, "tn": 1e12, "trillion": 1e12}
_FORWARD = re.compile(r"\b(expects?|expected|forecasts?|projects?|projected|targets?|plans?|will|guid(?:es|ance)|could|may|estimated?)\b", re.I)


def canonical_value(v: float, unit: str | None) -> float:
    """$70 'bn USD' and 7e10 'USD' are the same number."""
    u = (unit or "").replace("USD", " ").replace("_", " ")
    m = _UNIT_SCALE.search(u)
    return v * _SCALE[m.group(1).lower()] if m else v


def _rel(a: float, b: float) -> float:
    return abs(a - b) / max(abs(a), abs(b), 1e-12)


def origin_of(source_id: str, url: str | None, body: str | None) -> str:
    """Independence key: the wire service or report a story says it relies on, else the source itself."""
    from rejo.harness.origin import upstream

    return f"wire:{w}" if body and (w := upstream(body)) else f"src:{source_id}"


async def run(claim_ids: list[int] | None = None, limit: int = 20000) -> dict:
    """Check the given claims (or all unchecked ones). Idempotent: re-running recomputes status."""
    stats = {"checked": 0, "unverified": 0, "rescaled": 0, "verified": 0, "contradicted": 0, "single_source": 0, "stale": 0}
    today = datetime.now(timezone.utc).date()
    async with session() as s:
        q = select(Claim, Source, Item).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
        q = q.where(Claim.id.in_(claim_ids)) if claim_ids else q.where(Claim.status.is_(None))
        rows = (await s.execute(q.order_by(Claim.id).limit(limit))).all()
        for c, src, it in rows:
            stats["checked"] += 1
            note = []
            # 1. numeric receipt
            if c.value is not None and c.metric_key != "market_prob":
                v = verify(c.value, c.unit, c.quote, f"{it.title}\n{it.body[:20000]}")
                if v.status == "mismatch":
                    c.status, c.status_note, c.verified_value = "unverified", v.note, None
                    stats["unverified"] += 1
                    continue
                c.verified_value = v.verified_value
                if v.status == "derived":
                    stats["derived"] = stats.get("derived", 0) + 1
                if v.status == "rescaled":
                    stats["rescaled"] += 1
                note.append(v.note)
            else:
                c.verified_value = c.value
            # 2. corroboration / contradiction against other sources on the same entity+metric(+period)
            corro, contra = set(), []
            if c.metric_key and c.metric_key != "market_prob" and c.verified_value is not None and c.entity_ids:
                peers = (await s.execute(
                    select(Claim, Item.url, Item.body).join(Item, Item.id == Claim.item_id)
                    .where(Claim.id != c.id, Claim.metric_key == c.metric_key,
                           Claim.entity_ids.overlap(c.entity_ids), Claim.source_id != c.source_id,
                           Claim.as_of.between(c.as_of - timedelta(days=WINDOW), c.as_of + timedelta(days=WINDOW)),
                           Claim.status.is_distinct_from("unverified"), Claim.value.is_not(None))
                )).all()
                own = origin_of(c.source_id, it.url, it.body)
                for p, purl, pbody in peers:
                    # A reprint of the same wire story or report is not an independent source.
                    if (po := origin_of(p.source_id, purl, pbody)) == own:
                        continue
                    if (p.metric_period or None) != (c.metric_period or None) or not comparable(c, p):
                        continue
                    pv = canonical_value(p.verified_value if p.verified_value is not None else p.value, p.unit)
                    cv = canonical_value(c.verified_value, c.unit)
                    if _rel(pv, cv) <= AGREE:
                        corro.add(po)
                    elif _rel(pv, cv) > DISAGREE:
                        contra.append(p)
            for p in contra:
                a, b = sorted((c.id, p.id))
                await s.execute(insert(Contradiction).values(
                    claim_a=a, claim_b=b, kind="value",
                    detail=f"{c.metric_key}: {c.verified_value:g}{c.unit or ''} vs {(p.verified_value or p.value):g}{p.unit or ''}"
                ).on_conflict_do_nothing(constraint="uq_contradiction_pair"))
            primary = src.channel in PRIMARY_CHANNELS or it.kind in ("filing", "regulation") or (src.tier == "A" and src.channel != "X")
            if contra and not primary:
                c.status = "contradicted"
                note.append(f"{len(contra)} source(s) disagree")
            elif primary or len(corro) >= 1:
                c.status = "verified"
                note.append("primary record" if primary else f"corroborated by {len(corro)} other source(s)")
            else:
                c.status = "single_source"
            if (today - c.as_of).days > STALE_DAYS and c.status != "contradicted":
                c.status = "stale"
            c.status_note = "; ".join(x for x in note if x)[:500] or None
            stats[c.status] = stats.get(c.status, 0) + 1
        await s.commit()
    await update_reliability()
    return stats


async def update_reliability() -> int:
    """Per-source Beta(1,1) posterior: corroborated claims count for, contradicted/unverified against."""
    async with session() as s:
        rows = (await s.execute(
            select(Claim.source_id, Claim.status, Claim.status_note)
            .where(Claim.status.in_(["verified", "contradicted", "unverified"]))
        )).all()
        agg: dict[str, list[int]] = {}
        for sid, st, note in rows:
            a = agg.setdefault(sid, [0, 0, 0])
            # Only agreement from *other* sources is evidence of reliability; being a primary record is not.
            if st == "verified" and "corroborated by" not in (note or ""):
                continue
            a[{"verified": 0, "contradicted": 1, "unverified": 2}[st]] += 1
        for sid, (cor, con, unv) in agg.items():
            rel = (1 + cor) / (2 + cor + con + 0.5 * unv)
            await s.execute(insert(SourceReliability).values(source_id=sid, corroborated=cor, contradicted=con, unverified=unv,
                                                             reliability=rel, updated_at=datetime.now(timezone.utc))
                            .on_conflict_do_update(index_elements=[SourceReliability.source_id],
                                                   set_={"corroborated": cor, "contradicted": con, "unverified": unv,
                                                         "reliability": rel, "updated_at": datetime.now(timezone.utc)}))
        await s.commit()
    return len(agg)

"""Deterministic, explainable claim scoring. No model call.

score (0-100) = weighted sum of components, each kept in `score_parts`:
  prior        source tier from the tracker (A 1.0, B .75, C .45, U .5, X .05)
  provenance   first-hand records (filings, regulators, market prices, datasets) > issuer > press > social
  class        factual 1.0, signal .7, opinion .4
  novelty      1 - similarity to the closest claim on the same entities in the last 30 days
  corroboration  distinct *other* sources carrying a similar claim (independence; repeats of one origin count once)
  recency      half-life 30 days from as_of
  quant        +5 when the claim carries a number

decision: discard < 50 <= monitor < 61 <= investigate < 67 <= act (set from the observed score percentiles).
Final score = raw x (0.55 + 0.45 x relevance), +4 if verified, x0.6 if unverified (rejo/truth). The prior is the
tracker tier, blended with the source's learned track record once it has one (unrated sources use the record).
Tier X sources (excluded accounts) are capped at monitor: fetched, never citable by default.
Mirrors dragonfly's SourceEval contract (decision / tier / novelty / independence / provenance).
"""

from __future__ import annotations

import difflib
import math
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from rejo.db import Claim, Item, Source, session

TIER = {"A": 1.0, "B": 0.75, "C": 0.45, "U": 0.5, "X": 0.05}
PRIMARY_KINDS = {"filing", "regulation", "market", "dataset", "snapshot", "release"}
PRIMARY_CHANNELS = {"Filings & IR", "Government & market data", "Prediction markets", "GitHub & telemetry", "Papers"}
ISSUER_CHANNELS = {"Vendor blogs", "Research houses"}
SOCIAL_CHANNELS = {"X", "Reddit", "Medium", "LinkedIn", "Hacker News"}
CLASS = {"factual": 1.0, "signal": 0.7, "opinion": 0.4}
W = {"prior": 0.28, "provenance": 0.20, "class": 0.14, "novelty": 0.16, "corroboration": 0.12, "recency": 0.10}
THRESHOLDS = (("act", 67), ("investigate", 61), ("monitor", 50))  # ~top 4% / next 16% (2026-10-14, after relevance + truth)

_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to in on for and or is are was were be by with as at from that this its it has have will".split())


def tokens(s: str) -> set[str]:
    return {w for w in _WORD.findall(s.lower()) if w not in _STOP and len(w) > 2}


def similarity(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    jac = len(ta & tb) / len(ta | tb)
    return max(jac, difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() * 0.9)


def provenance(src: Source, item: Item) -> float:
    if item.kind in PRIMARY_KINDS or src.channel in PRIMARY_CHANNELS:
        return 1.0
    if src.channel in ISSUER_CHANNELS:
        return 0.8
    if src.channel in SOCIAL_CHANNELS:
        return 0.4
    if item.kind == "headline":
        return 0.55
    return 0.65


def decide(score: float, tier: str | None, status: str | None = None) -> str:
    d = next((name for name, t in THRESHOLDS if score >= t), "discard")
    if tier == "X" and d in ("investigate", "act"):
        return "monitor"
    if status == "unverified" and d in ("investigate", "act"):
        return "monitor"   # a number not in its own quote is never actionable
    if status == "contradicted" and d == "act":
        return "investigate"
    return d


def prior(src: Source, reliability: dict[str, tuple[float, int]]) -> float:
    """Tracker tier where it exists; otherwise the source's learned track record (Beta posterior)."""
    rel, n = reliability.get(src.id, (0.5, 0))
    if src.tier in ("A", "B", "C", "X"):
        base = TIER[src.tier]
        return round(0.7 * base + 0.3 * rel, 3) if n >= 5 else base
    return round(0.35 + 0.5 * rel, 3) if n >= 3 else 0.5


def relevance(c: Claim, coverage: set[int], stack: set[int]) -> float:
    """1.0 your coverage (watchlists/theses) · 0.85 a universe company (any industry) · 0.65 any resolved entity · 0.3 none."""
    ids = set(c.entity_ids or [])
    if ids & coverage:
        return 1.0
    if ids & stack:
        return 0.85
    if ids:
        return 0.65
    return 0.3


def score_claim(c: Claim, src: Source, item: Item, neighbours: list[tuple[Claim, str]], today: date,
                reliability: dict[str, tuple[float, int]] | None = None, coverage: set[int] | None = None,
                stack: set[int] | None = None) -> tuple[float, str, dict]:
    sims = [(similarity(c.text, n.text), n, nsrc) for n, nsrc in neighbours]
    max_sim = max((s for s, _, _ in sims), default=0.0)
    corroborating = {nsrc for s, n, nsrc in sims if s >= 0.45 and nsrc != src.id}
    age = max(0, (today - c.as_of).days)
    parts = {
        "prior": prior(src, reliability or {}),
        "provenance": provenance(src, item),
        "class": CLASS.get(c.evidence_class, 0.5),
        "novelty": round(1.0 - max_sim, 3),
        "corroboration": round(min(1.0, len(corroborating) / 3), 3),
        "recency": round(math.exp(-math.log(2) * age / 30), 3),
    }
    raw = 100 * sum(W[k] * v for k, v in parts.items()) + (5 if c.value is not None and c.status != "unverified" else 0)
    rel = relevance(c, coverage or set(), stack or set())
    total = raw * (0.55 + 0.45 * rel)
    if c.status == "verified":
        total += 4
    elif c.status == "unverified":
        total *= 0.6
    total = round(min(100.0, total), 1)
    c.relevance = rel
    parts.update({"corroborating_sources": sorted(corroborating)[:10], "closest_sim": round(max_sim, 3),
                  "tier": src.tier, "weights": W, "relevance": rel, "status": c.status, "raw": round(raw, 1)})
    return total, decide(total, src.tier, c.status), parts


async def _context(s) -> tuple[dict, set[int], set[int]]:
    from sqlalchemy import text

    from rejo.db import SourceReliability

    rel = {sid: (r, cor + con + unv) for sid, r, cor, con, unv in (await s.execute(select(
        SourceReliability.source_id, SourceReliability.reliability, SourceReliability.corroborated,
        SourceReliability.contradicted, SourceReliability.unverified))).all()}
    coverage = set((await s.execute(text("""
        SELECT entity_id FROM watchlist_entities
        UNION SELECT unnest(c.entity_ids) FROM thesis_claims tc JOIN claims c ON c.id = tc.claim_id
        JOIN theses t ON t.id = tc.thesis_id WHERE t.superseded_by IS NULL
        UNION SELECT unnest(f.entity_ids) FROM falsifiers f WHERE f.status = 'open'"""))).scalars().all())
    # Core coverage: universe companies in every industry, the seeded entities and anything with a public ticker.
    stack = set((await s.execute(text(
        "SELECT DISTINCT entity_id FROM entity_aliases WHERE rule = 'seed' UNION SELECT id FROM entities WHERE ticker IS NOT NULL OR in_universe"
    ))).scalars().all())
    return rel, coverage, stack


async def score_pending(limit: int = 2000, rescore: bool = False) -> int:
    """Score claims that have no score yet (or all, with rescore=True).
    Neighbours = claims sharing an entity in the 30 days before."""
    today = datetime.now(timezone.utc).date()
    n = 0
    async with session() as s:
        reliability, coverage, stack = await _context(s)
        q = select(Claim, Source, Item).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
        if not rescore:
            q = q.where(Claim.score.is_(None))
        rows = (await s.execute(q.order_by(Claim.id).limit(limit))).all()
        for c, src, item in rows:
            q = (select(Claim, Claim.source_id).where(Claim.id != c.id, Claim.as_of <= c.as_of,
                                                     Claim.as_of >= c.as_of - timedelta(days=30), Claim.id < c.id))
            if c.entity_ids:
                q = q.where(Claim.entity_ids.overlap(c.entity_ids))
            elif c.metric:
                q = q.where(Claim.metric == c.metric)
            else:
                q = q.where(Claim.source_id == c.source_id)
            neighbours = [(nc, nsrc) for nc, nsrc in (await s.execute(q.order_by(Claim.id.desc()).limit(80))).all()]
            c.score, c.decision, c.score_parts = score_claim(c, src, item, neighbours, today, reliability, coverage, stack)
            n += 1
        await s.commit()
    return n

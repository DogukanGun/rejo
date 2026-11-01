"""Has a topic earned a thesis? Pure code over the claims table: no model is asked.

A topic is an entity, an entity's reported metric, or an entity receiving read-across (ripples). It is ready
when the evidence is strong (enough act/investigate claims), independent (many sources, none dominant),
trusted (verified or tier-A), and not already covered by a live thesis's evidence.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select

from rejo.db import (AutoCandidate, BeliefUpdate, Claim, Entity, Ripple, Source, Thesis, ThesisClaim,
                     WatchlistEntity, session)

WINDOW_DAYS = 30
TOPIC_KINDS = ("company", "technology", "product", "market", "org", "chain", "protocol", "token")

# (need, label) per gate; metric and ripple topics have their own, smaller, gates.
GATES = {
    "entity": {"strength": 12, "sources": 6, "max_share": 0.40, "trusted": 3},
    "metric": {"strength": 4, "sources": 3, "max_share": 0.50, "trusted": 1},
    "ripple": {"strength": 3, "sources": 2, "max_share": 0.60, "trusted": 0},
}
COVERED_SHARE = 0.25   # a live thesis already holds this share of the topic's evidence -> covered
MOMENTUM_MIN = 1.5


@dataclass
class Topic:
    key: str
    kind: str
    label: str
    entity_ids: list[int]
    metric_key: str | None = None
    claims: list[tuple[Claim, Source]] = field(default_factory=list)
    ripples: int = 0
    ripple_from: set[int] = field(default_factory=set)
    stats: dict = field(default_factory=dict)
    score: float = 0.0
    state: str = "watching"
    reason: str = ""
    covered_by: int | None = None

    @property
    def claim_ids(self) -> list[int]:
        return [c.id for c, _ in sorted(self.claims, key=lambda r: -(r[0].score or 0))][:60]


def _at(d: date | None) -> datetime:
    d = d or datetime.now(timezone.utc).date()
    return datetime.combine(d, time.max, tzinfo=timezone.utc)


async def _strong_claims(s, start: date, end: date) -> list[tuple[Claim, Source]]:
    return (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id).where(
        Claim.superseded_by.is_(None), Claim.decision.in_(["act", "investigate"]),
        Claim.status.is_distinct_from("unverified"), Claim.metric_key.is_distinct_from("market_prob"),
        Claim.as_of >= start, Claim.as_of <= end))).all()


async def _live_evidence(s, as_of: date | None) -> dict[int, tuple[Thesis, set[int]]]:
    """Live theses -> the claims they already hold (cited or used in a belief update)."""
    q = select(Thesis).where(Thesis.superseded_by.is_(None), Thesis.status.in_(["active", "needs_review", "draft"]))
    if as_of:  # a replay only sees theses that existed at the cutoff
        q = q.where(Thesis.created_at <= _at(as_of))
    out: dict[int, tuple[Thesis, set[int]]] = {}
    for t in (await s.scalars(q)).all():
        held = set((await s.scalars(select(ThesisClaim.claim_id).where(ThesisClaim.thesis_id == t.id))).all())
        held |= {i for i in (await s.scalars(select(BeliefUpdate.claim_id).where(BeliefUpdate.thesis_id == t.id))).all() if i}
        out[t.id] = (t, held)
    return out


def evaluate(t: Topic, end: date) -> None:
    g = GATES[t.kind]
    srcs = Counter(src.id for _, src in t.claims)
    n = len(t.claims) if t.kind != "ripple" else t.ripples
    top_src, top_n = (srcs.most_common(1)[0] if srcs else (None, 0))
    share = top_n / len(t.claims) if t.claims else 1.0
    trusted = sum(1 for c, src in t.claims if c.status == "verified" or src.tier == "A")
    recent = sum(1 for c, _ in t.claims if c.as_of > end - timedelta(days=7))
    v7, v30 = recent / 7, len(t.claims) / WINDOW_DAYS
    momentum = round(v7 / v30, 2) if v30 else 0.0
    n_sources = len(srcs) if t.kind != "ripple" else len(t.ripple_from)
    gates = {
        "strength": [n, g["strength"], n >= g["strength"]],
        "sources": [n_sources, g["sources"], n_sources >= g["sources"]],
        "independence": [round(share, 2), g["max_share"], share <= g["max_share"] or t.kind == "ripple"],
        "trusted": [trusted, g["trusted"], trusted >= g["trusted"]],
    }
    top_name = next((src.name for _, src in t.claims if src.id == top_src), None)
    t.stats = {"strong": len(t.claims), "sources": len(srcs), "top_source": top_name, "top_share": round(share, 2),
               "trusted": trusted, "recent_7d": recent, "momentum": momentum, "ripples": t.ripples, "gates": gates,
               "window": [str(end - timedelta(days=WINDOW_DAYS)), str(end)]}
    independence = max(0.0, 1 - share) if t.kind != "ripple" else 1.0
    t.score = round(n * independence * (1 + min(momentum, 3)) * (1 + min(n_sources, 20) / 20), 2)
    failed = [k for k, (_, _, ok) in gates.items() if not ok]
    if failed:
        t.state, t.reason = "watching", "needs " + ", ".join(failed)
    else:
        t.state, t.reason = "ready", f"{n} strong claims from {n_sources} sources, {trusted} verified/primary"


async def topics(as_of: date | None = None) -> list[Topic]:
    """Every topic with at least a little evidence, gated and scored, best first."""
    end = as_of or datetime.now(timezone.utc).date()
    start = end - timedelta(days=WINDOW_DAYS)
    async with session() as s:
        rows = await _strong_claims(s, start, end)
        kinds = dict((await s.execute(select(Entity.id, Entity.kind))).all())
        names = dict((await s.execute(select(Entity.id, Entity.name))).all())
        watched = set((await s.scalars(select(WatchlistEntity.entity_id))).all())
        rq = select(Ripple.to_entity, Ripple.from_entity).where(
            Ripple.created_at >= _at(end) - timedelta(days=7), Ripple.created_at <= _at(end))
        ripples = (await s.execute(rq)).all()
        live = await _live_evidence(s, as_of)
        prior = {c.topic_key: c for c in (await s.scalars(select(AutoCandidate))).all()} if not as_of else {}

    by: dict[str, Topic] = {}
    for c, src in rows:
        for eid in set(c.entity_ids or []):
            if kinds.get(eid) not in TOPIC_KINDS:
                continue
            by.setdefault(f"entity:{eid}", Topic(f"entity:{eid}", "entity", names[eid], [eid])).claims.append((c, src))
            if c.metric_key:
                k = f"metric:{eid}:{c.metric_key}"
                by.setdefault(k, Topic(k, "metric", f"{names[eid]} · {c.metric_key}", [eid], c.metric_key)).claims.append((c, src))
    for to, frm in ripples:
        if kinds.get(to) not in TOPIC_KINDS:
            continue
        t = by.setdefault(f"ripple:{to}", Topic(f"ripple:{to}", "ripple", f"Read-across into {names.get(to, to)}", [to]))
        t.ripples += 1
        t.ripple_from.add(frm)
    for t in by.values():
        if t.kind == "ripple":
            t.claims = list(by.get(f"entity:{t.entity_ids[0]}", Topic("", "entity", "", [])).claims)

    out = []
    for t in by.values():
        if len(t.claims) < 3 and t.ripples < 2:
            continue
        evaluate(t, end)
        if any(e in watched for e in t.entity_ids):
            t.score = round(t.score * 1.5, 2)
        ids = {c.id for c, _ in t.claims}
        for tid, (th, held) in live.items():
            share = len(ids & held) / len(ids) if ids else 0
            if share >= COVERED_SHARE:
                t.covered_by, t.stats["covered_share"] = tid, round(share, 2)
                if t.state == "ready":
                    t.state, t.reason = "covered", f"thesis #{tid} already holds {share:.0%} of this evidence"
                break
        p = prior.get(t.key)
        now = datetime.now(timezone.utc)
        if p is not None and p.muted_until and p.muted_until > now:
            t.state, t.reason = "dismissed", f"dismissed; muted until {p.muted_until.date()}"
        out.append(t)
    out.sort(key=lambda t: (t.state == "ready", t.score), reverse=True)
    return out


async def refresh(keep: int = 80) -> list[Topic]:
    """Recompute readiness and persist the leaderboard (built/dismissed history is kept)."""
    ts = await topics()
    async with session() as s:
        prior = {c.topic_key: c for c in (await s.scalars(select(AutoCandidate))).all()}
        now = datetime.now(timezone.utc)
        for t in ts[:keep]:
            c = prior.get(t.key)
            if c is None:
                c = AutoCandidate(topic_key=t.key, kind=t.kind)
                s.add(c)
            c.label, c.entity_ids, c.metric_key, c.score = t.label, t.entity_ids, t.metric_key, t.score
            c.stats, c.claim_ids, c.updated_at = {**t.stats, "covered_by": t.covered_by}, t.claim_ids, now
            # A topic already attempted (built or skipped) is retried only after a week, and only on fresh momentum.
            retry = (t.state == "ready" and t.stats["momentum"] >= MOMENTUM_MIN
                     and (c.built_at is None or now - c.built_at > timedelta(days=7)))
            if t.state == "dismissed" or c.state not in ("built", "skipped") or retry:
                c.state, c.reason = t.state, t.reason
        await s.commit()
    return ts

"""Hybrid retrieval over claims: full-text (Postgres websearch tsquery) + entity overlap
(+ vector similarity when embeddings exist). Superseded, discarded and post-cutoff
claims are excluded, which is what makes blind replay honest."""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import Claim, EntityAlias, Source
from rejo.evidence.entities import normalise


async def entity_ids(s: AsyncSession, names: list[str]) -> list[int]:
    keys = {n.lower().lstrip("$") for n in names} | {normalise(n) for n in names}
    rows = await s.scalars(select(EntityAlias.entity_id).where(EntityAlias.alias.in_(keys)))
    return sorted(set(rows.all()))


async def search_claims(s: AsyncSession, queries: list[str], ents: list[int], *, as_of: date | None = None,
                        per_query: int = 15, cap: int = 90) -> list[tuple[Claim, Source]]:
    base = (select(Claim, Source).join(Source, Source.id == Claim.source_id)
            .where(Claim.superseded_by.is_(None), or_(Claim.decision.is_(None), Claim.decision != "discard")))
    if as_of:
        base = base.where(Claim.as_of <= as_of)
    found: dict[int, tuple[Claim, Source, float]] = {}

    for q in queries:
        # Any-term match, ranked by how many terms hit: an all-terms AND is too strict for short keyword plans.
        words = [w for w in re.findall(r"[\w$.-]+", q) if w.upper() not in ("AND", "OR", "NOT")]
        if not words:
            continue
        tsq = func.websearch_to_tsquery("english", " or ".join(words))
        rank = func.ts_rank_cd(Claim.tsv, tsq)
        rows = (await s.execute(base.add_columns(rank).where(Claim.tsv.op("@@")(tsq))
                                .order_by((rank * func.coalesce(Claim.score, 50)).desc()).limit(per_query))).all()
        for c, src, r in rows:
            prev = found.get(c.id)
            found[c.id] = (c, src, max(prev[2] if prev else 0, float(r) * (c.score or 50)))
    if ents:
        rows = (await s.execute(base.where(Claim.entity_ids.overlap(ents))
                                .order_by(func.coalesce(Claim.score, 0).desc(), Claim.as_of.desc()).limit(cap))).all()
        for c, src in rows:
            overlap = len(set(c.entity_ids) & set(ents))
            found.setdefault(c.id, (c, src, overlap * (c.score or 50) / 100))
    ranked = sorted(found.values(), key=lambda x: -x[2])[:cap]
    return [(c, src) for c, src, _ in ranked]


def evidence_block(rows: list[tuple[Claim, Source]]) -> str:
    """The evidence the drafting model sees: id, date, source+tier, class, score, text, quote."""
    lines = []
    for c, src in rows:
        num = f" [{c.metric}={c.value}{c.unit or ''}]" if c.metric and c.value is not None else ""
        lines.append(f"#{c.id} | {c.as_of} | {src.name} ({src.channel}, tier {src.tier or 'U'}) | {c.evidence_class} | "
                     f"score {c.score or '-'}{num}\n  {c.text}\n  quote: \"{c.quote[:300]}\"")
    return "\n".join(lines)

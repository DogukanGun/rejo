"""Mark notes stale when new evidence touches them. SQL only, no model: called on every batch."""

from __future__ import annotations

from sqlalchemy import text

from rejo.db import session


async def claims(claim_ids: list[int]) -> int:
    """A claim naming a company dirties its note; a claim naming both ends of a link dirties the edge note."""
    if not claim_ids:
        return 0
    async with session() as s:
        r = await s.execute(text("""
            UPDATE notes n SET dirty = true, dirty_since = coalesce(n.dirty_since, now())
            FROM claims c
            WHERE c.id = ANY(:ids) AND coalesce(c.decision, '') <> 'discard'
              AND c.source_id <> 'rejo:company-signals' AND (
                  (n.kind = 'entity' AND n.entity_id = ANY(c.entity_ids))
               OR (n.kind = 'edge' AND n.src_id = ANY(c.entity_ids) AND n.dst_id = ANY(c.entity_ids)))"""), {"ids": claim_ids})
        await s.commit()
    return r.rowcount or 0


async def pair(a: int, b: int) -> int:
    """A ripple or a newly stated relation between a and b dirties every note on that pair."""
    async with session() as s:
        r = await s.execute(text("""UPDATE notes SET dirty = true, dirty_since = coalesce(dirty_since, now())
            WHERE kind = 'edge' AND ((src_id = :a AND dst_id = :b) OR (src_id = :b AND dst_id = :a))"""), {"a": a, "b": b})
        await s.commit()
    return r.rowcount or 0

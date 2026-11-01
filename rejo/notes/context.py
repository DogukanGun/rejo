"""Pick and trim notes for a prompt: the CAG context-injection step."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from rejo.db import session
from rejo.notes.render import body_without_front


def _trim(md: str, chars: int) -> str:
    body = body_without_front(md)
    # Drop the long, low-value tail sections from the prompt copy.
    for cut in ("\n## Open questions", "\n## Read-across history", "\n## What changed"):
        if len(body) > chars and cut in body:
            body = body[: body.index(cut)]
    return body[:chars]


async def for_entities(entity_ids: list[int], budget_chars: int = 14000, edges_per_entity: int = 3) -> str:
    """Company notes for the entities in play, the edge notes between them, and each one's strongest edges."""
    if not entity_ids:
        return ""
    ids = list(dict.fromkeys(entity_ids))[:8]
    async with session() as s:
        comp = (await s.execute(text("""SELECT path FROM notes WHERE kind = 'entity' AND version > 0 AND entity_id = ANY(:i)
            ORDER BY array_position(CAST(:i AS int[]), entity_id)"""), {"i": ids})).scalars().all()
        between = (await s.execute(text("""SELECT path FROM notes WHERE kind = 'edge' AND version > 0
            AND src_id = ANY(:i) AND dst_id = ANY(:i) ORDER BY priority DESC LIMIT 8"""), {"i": ids})).scalars().all()
        around = (await s.execute(text("""SELECT path FROM (
              SELECT path, priority, row_number() OVER (PARTITION BY coalesce(CASE WHEN src_id = ANY(:i) THEN src_id END, dst_id)
                                                         ORDER BY (basis = 'evidence') DESC, priority DESC) rk
              FROM notes WHERE kind = 'edge' AND version > 0 AND (src_id = ANY(:i) OR dst_id = ANY(:i))) x
            WHERE rk <= :k"""), {"i": ids, "k": edges_per_entity})).scalars().all()
    parts, used = [], 0
    for path in list(dict.fromkeys([*comp, *between, *around])):
        p = Path(path)
        if not p.exists():
            continue
        chunk = _trim(p.read_text(encoding="utf-8"), 2600 if path in comp else 1400)
        if used + len(chunk) > budget_chars:
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n\n---\n\n".join(parts)

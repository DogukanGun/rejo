"""Note rows, file paths and versions. Files under data/notes/ are the readable copy; every version is in note_versions."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Entity, Note, NoteVersion, session

ROOT = Path("data/notes")
UNDIRECTED = {"competitor_of", "partner_of", "peer"}


def slug(e_name: str, ticker: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "-", (ticker or e_name)).strip("-")[:40] or "x"


def edge_key(src: int, dst: int, kind: str) -> tuple[str, int, int]:
    """Undirected kinds are stored once per pair (lower id first); supplier_of keeps its direction."""
    if kind in UNDIRECTED and src > dst:
        src, dst = dst, src
    return f"edge:{src}:{dst}:{kind}", src, dst


def entity_path(e: Entity) -> str:
    return str(ROOT / "companies" / f"{slug(e.name, e.ticker)}.md")


def edge_path(a: Entity, b: Entity, kind: str) -> str:
    return str(ROOT / "edges" / f"{slug(a.name, a.ticker)}__{slug(b.name, b.ticker)}__{kind}.md")


async def ensure_all() -> dict:
    """A row for every universe company and every company<->company link (co-mention peers excluded). Idempotent."""
    async with session() as s:
        ents = {e.id: e for e in (await s.scalars(select(Entity))).all()}
        n_ent = n_edge = 0
        for e in ents.values():
            if not e.in_universe:
                continue
            pr = math.log10(max(e.market_cap or 1e9, 1e9))  # 9..13
            r = await s.execute(insert(Note).values(kind="entity", key=f"entity:{e.id}", entity_id=e.id, path=entity_path(e),
                                                    priority=pr, dirty=True, dirty_since=datetime.now(timezone.utc))
                                .on_conflict_do_nothing(index_elements=["key"]))
            n_ent += r.rowcount or 0
        links = (await s.execute(text("""SELECT src, dst, kind, max(weight) w, bool_or(origin <> 'sector') curated
            FROM entity_links WHERE kind <> 'peer' AND origin <> 'proposed'
              -- research links to private / non-covered suppliers live in the supply web, not as connection notes
              AND (origin <> 'research' OR (src IN (SELECT id FROM entities WHERE in_universe) AND dst IN (SELECT id FROM entities WHERE in_universe)))
            GROUP BY src, dst, kind"""))).all()
        for src, dst, kind, w, curated in links:
            key, a, b = edge_key(src, dst, kind)
            if a not in ents or b not in ents:
                continue
            ea, eb = ents[a], ents[b]
            pr = (w or 0.5) * 5 + (3 if curated else 0) + (math.log10(max((ea.market_cap or 1e9) + (eb.market_cap or 1e9), 1e9)) - 9)
            r = await s.execute(insert(Note).values(kind="edge", key=key, src_id=a, dst_id=b, link_kind=kind,
                                                    path=edge_path(ea, eb, kind), priority=pr, dirty=True,
                                                    dirty_since=datetime.now(timezone.utc))
                                .on_conflict_do_nothing(index_elements=["key"]))
            n_edge += r.rowcount or 0
        await s.commit()
    return {"entity_notes_added": n_ent, "edge_notes_added": n_edge}


async def save(note_id: int, markdown: str, headline: str, evidence: list[int], changed: list[str], basis: str | None = None) -> bool:
    """Write the file and a new version unless the content is unchanged. Returns True when a version was created."""
    h = hashlib.sha256(markdown.split("\n---\n", 1)[-1].encode()).hexdigest()  # ignore front-matter timestamps
    async with session() as s:
        n = await s.get(Note, note_id)
        now = datetime.now(timezone.utc)
        n.dirty, n.dirty_since, n.last_built_at = False, None, now
        if n.content_hash == h:
            await s.commit()
            return False
        n.version += 1
        n.content_hash, n.headline, n.evidence_claim_ids = h, headline[:500], sorted(set(evidence))[:500]
        if basis:
            n.basis = basis
        s.add(NoteVersion(note_id=n.id, version=n.version, markdown=markdown, changed={"lines": changed[:20]}))
        p = Path(n.path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(markdown, encoding="utf-8")
        await s.commit()
    return True


async def read(note_id: int) -> str | None:
    async with session() as s:
        n = await s.get(Note, note_id)
    if n is None:
        return None
    p = Path(n.path)
    return p.read_text(encoding="utf-8") if p.exists() else None

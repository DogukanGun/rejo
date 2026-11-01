"""Living notes: read a company or connection note (current or any version), recent changes, search, rebuild."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.api.lens import Lens, lens_dep
from rejo.db import Note, get_session
from rejo.notes import run, store

router = APIRouter()
_job: dict = {"task": None, "last": None}


async def _payload(s: AsyncSession, n: Note, version: int | None = None) -> dict:
    md = None
    if version and version != n.version:
        md = await s.scalar(text("SELECT markdown FROM note_versions WHERE note_id = :i AND version = :v"), {"i": n.id, "v": version})
    if md is None:
        md = await store.read(n.id)
    versions = (await s.execute(text("""SELECT version, created_at, changed FROM note_versions WHERE note_id = :i
        ORDER BY version DESC LIMIT 50"""), {"i": n.id})).mappings().all()
    return {"id": n.id, "kind": n.kind, "key": n.key, "entity_id": n.entity_id, "src_id": n.src_id, "dst_id": n.dst_id,
            "link_kind": n.link_kind, "version": version or n.version, "latest": n.version, "headline": n.headline,
            "basis": n.basis, "dirty": n.dirty, "last_built_at": n.last_built_at, "markdown": md,
            "versions": [dict(v) for v in versions]}


@router.get("/notes/entity/{eid}")
async def entity_note(eid: int, version: int | None = None, s: AsyncSession = Depends(get_session)):
    n = await s.scalar(text("SELECT id FROM notes WHERE kind = 'entity' AND entity_id = :e"), {"e": eid})
    if not n:
        raise HTTPException(404, "no note for this entity")
    note = await s.get(Note, n)
    edges = (await s.execute(text("""SELECT n.id, n.link_kind, n.headline, n.basis, n.version, n.src_id, n.dst_id,
            ea.name a_name, eb.name b_name FROM notes n JOIN entities ea ON ea.id = n.src_id JOIN entities eb ON eb.id = n.dst_id
        WHERE n.kind = 'edge' AND (n.src_id = :e OR n.dst_id = :e)
        ORDER BY (n.basis = 'evidence') DESC NULLS LAST, n.priority DESC LIMIT 30"""), {"e": eid})).mappings().all()
    return {**await _payload(s, note, version), "edges": [dict(r) for r in edges]}


@router.get("/notes/edge")
async def edge_note(a: int, b: int, kind: str | None = None, version: int | None = None, s: AsyncSession = Depends(get_session)):
    n = await s.scalar(text("""SELECT id FROM notes WHERE kind = 'edge' AND ((src_id = :a AND dst_id = :b) OR (src_id = :b AND dst_id = :a))
        AND (CAST(:k AS text) IS NULL OR link_kind = :k) ORDER BY priority DESC LIMIT 1"""), {"a": a, "b": b, "k": kind})
    if not n:
        raise HTTPException(404, "no note for this connection")
    return await _payload(s, await s.get(Note, n), version)


@router.get("/notes/{nid}")
async def note(nid: int, version: int | None = None, s: AsyncSession = Depends(get_session)):
    n = await s.get(Note, nid)
    if not n:
        raise HTTPException(404)
    return await _payload(s, n, version)


@router.get("/notes")
async def recent(kind: str | None = None, sector: str | None = None, basis: str | None = None, q: str | None = None,
                 limit: int = Query(60, le=300), lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    """Recently rewritten notes (what changed first), filterable; q searches headlines and the latest Markdown."""
    rows = (await s.execute(text("""
        SELECT n.id, n.kind, n.link_kind, n.headline, n.basis, n.version, n.last_built_at, n.dirty, n.entity_id, n.src_id, n.dst_id,
               coalesce(e.name, ea.name || ' · ' || eb.name) title, coalesce(e.sector, ea.sector) sector,
               (SELECT changed FROM note_versions v WHERE v.note_id = n.id ORDER BY version DESC LIMIT 1) changed
        FROM notes n LEFT JOIN entities e ON e.id = n.entity_id
        LEFT JOIN entities ea ON ea.id = n.src_id LEFT JOIN entities eb ON eb.id = n.dst_id
        WHERE n.version > 0 AND (CAST(:k AS text) IS NULL OR n.kind = :k)
          AND (CAST(:sec AS text) IS NULL OR coalesce(e.sector, ea.sector) = :sec OR eb.sector = :sec)
          AND (CAST(:b AS text) IS NULL OR n.basis = :b)
          AND (CAST(:lids AS int[]) IS NULL OR n.entity_id = ANY(CAST(:lids AS int[])) OR n.src_id = ANY(CAST(:lids AS int[]))
               OR n.dst_id = ANY(CAST(:lids AS int[])))
          AND (CAST(:q AS text) IS NULL OR n.headline ILIKE '%' || :q || '%' OR coalesce(e.name, ea.name || eb.name) ILIKE '%' || :q || '%'
               OR EXISTS (SELECT 1 FROM note_versions v WHERE v.note_id = n.id AND v.version = n.version AND v.markdown ILIKE '%' || :q || '%'))
        ORDER BY n.last_built_at DESC NULLS LAST LIMIT :n"""), {"k": kind, "sec": sector, "b": basis, "q": q, "n": limit, "lids": lens.ids})).mappings().all()
    return {"items": [dict(r) for r in rows], "status": await run.status()}


@router.post("/notes/rebuild")
async def rebuild(max_notes: int = Query(60, le=300)):
    if _job["task"] and not _job["task"].done():
        return {"started": False, "running": True}

    async def go():
        _job["last"] = await run.rebuild(max_notes=max_notes)

    _job["task"] = asyncio.create_task(go())
    return {"started": True}

"""Thesis documents: open (seed + collab token), the document as JSON, publish as a new version, and comments."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import oid, person
from rejo.config import settings
from rejo.db import Thesis, ThesisDoc, get_session
from rejo.thesis.access import can_edit, get_ours

router = APIRouter(tags=["docs"])


async def ensure_doc(s: AsyncSession, t: Thesis) -> ThesisDoc:
    """The lineage's document, seeded from the current version the first time it is opened."""
    from rejo.docs.seed import seed

    d = await s.get(ThesisDoc, t.lineage_id)
    if d is None:
        d = ThesisDoc(lineage_id=t.lineage_id, org_id=t.org_id, json=await seed(t.id), seeded_from=t.id, updated_by=person())
        s.add(d)
        await s.commit()
    return d


@router.get("/theses/{tid}/doc")
async def open_doc(tid: int, req: Request, s: AsyncSession = Depends(get_session)):
    """Everything the editor needs: the collab address, a 10-minute token, whether this user may edit."""
    from rejo.docs import tokens

    t = await get_ours(s, tid)
    d = await ensure_doc(s, t)
    u = getattr(req.state, "user", None)
    name = (u.name or u.email.split("@")[0]) if u else "Owner"
    readonly = not can_edit(t)
    doc = f"thesis-{t.lineage_id}"
    return {"doc": doc, "url": settings().collab_url, "readonly": readonly, "lineage_id": t.lineage_id,
            "token": tokens.issue(user_id=person(), name=name, org_id=t.org_id, doc=doc, readonly=readonly),
            "user": {"id": person(), "name": name}, "published_version": d.published_version,
            "updated_at": d.updated_at, "seed": d.json if d.ydoc is None else None}


class PublishIn(BaseModel):
    note: str = Field("", max_length=1000)


@router.post("/theses/{tid}/publish-doc")
async def publish_doc(tid: int, body: PublishIn | None = None, s: AsyncSession = Depends(get_session)):
    from rejo.docs.publish import publish

    t = await get_ours(s, tid)
    if not can_edit(t):
        raise HTTPException(403, "publishing needs the editor role")
    v = await publish(t.lineage_id, (body or PublishIn()).note)
    return {"thesis_id": v.id, "version": v.version, "status": v.status}


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    anchor: dict | None = None
    quote: str | None = Field(None, max_length=1000)
    mentions: list[int] = []


@router.get("/theses/{tid}/comments")
async def comments(tid: int, resolved: bool = True, s: AsyncSession = Depends(get_session)):
    from rejo.docs.comments import threads

    t = await get_ours(s, tid)
    return {"threads": await threads(t, resolved)}


@router.post("/theses/{tid}/comments")
async def new_comment(tid: int, body: CommentIn, s: AsyncSession = Depends(get_session)):
    from rejo.docs.comments import add

    t = await get_ours(s, tid)   # viewers comment too
    return await add(t, body.body, anchor=body.anchor, quote=body.quote, mentions=body.mentions)


@router.post("/theses/{tid}/comments/{thread_id}/reply")
async def reply(tid: int, thread_id: str, body: CommentIn, s: AsyncSession = Depends(get_session)):
    from rejo.docs.comments import add

    t = await get_ours(s, tid)
    return await add(t, body.body, mentions=body.mentions, thread_id=thread_id)


@router.post("/theses/{tid}/comments/{thread_id}/{action}")
async def resolve(tid: int, thread_id: str, action: str, s: AsyncSession = Depends(get_session)):
    from rejo.docs.comments import resolve as do

    if action not in ("resolve", "reopen"):
        raise HTTPException(404)
    t = await get_ours(s, tid)
    return await do(t, thread_id, reopen=action == "reopen")


@router.get("/team/people")
async def people():
    """Colleagues to @mention (any role)."""
    from sqlalchemy import text

    from rejo.db import session

    async with session() as s:
        rows = (await s.execute(text("""SELECT u.id, coalesce(u.name, split_part(u.email, '@', 1)) name, m.role
            FROM memberships m JOIN users u ON u.id = m.user_id WHERE m.org_id = :o AND u.status = 'active'
            ORDER BY 2"""), {"o": oid()})).mappings().all()
    return [dict(r) for r in rows]



"""Comments in a thesis document. A thread starts on a passage (anchored with Yjs relative positions, so it follows
the text while colleagues edit) and collects replies; it can be resolved and reopened. Only members of the thesis's
company see or write them; mentioning a colleague puts the comment in their inbox (and emails them)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select, text

from rejo.auth import email, oid, person
from rejo.config import settings
from rejo.db import DocComment, Membership, Thesis, User, session


async def members(s, org_id: int) -> dict[int, User]:
    rows = (await s.execute(select(User).join(Membership, Membership.user_id == User.id).where(Membership.org_id == org_id))).scalars().all()
    return {u.id: u for u in rows}


async def threads(t: Thesis, include_resolved: bool = True) -> list[dict]:
    async with session() as s:
        rows = (await s.scalars(select(DocComment).where(DocComment.lineage_id == t.lineage_id, DocComment.org_id == oid())
                                .order_by(DocComment.created_at))).all()
        people = await members(s, oid())
    by: dict[str, dict] = {}
    for c in rows:
        th = by.get(c.thread_id)
        item = {"id": c.id, "user_id": c.user_id, "author": _name(people.get(c.user_id)), "body": c.body,
                "mentions": c.mentions, "created_at": c.created_at}
        if th is None:
            by[c.thread_id] = {"thread_id": c.thread_id, "anchor": c.anchor, "quote": c.quote, "resolved_at": c.resolved_at,
                               "resolved_by": _name(people.get(c.resolved_by)) if c.resolved_by else None, "comments": [item]}
        else:
            th["comments"].append(item)
    out = list(by.values())
    return out if include_resolved else [x for x in out if not x["resolved_at"]]


def _name(u: User | None) -> str:
    return (u.name or u.email.split("@")[0]) if u else "rejo"


async def _notify(t: Thesis, c: DocComment) -> None:
    if not c.mentions:
        return
    async with session() as s:
        people = await members(s, t.org_id or oid())
    me = _name(people.get(c.user_id))
    for m in set(c.mentions):
        if m in people and m != c.user_id:
            await email.mentioned(people[m].email, me, t.title, c.quote, c.body,
                                  f"{settings().app_url}/theses/{t.id}?tab=document")


async def add(t: Thesis, body: str, *, anchor: dict | None = None, quote: str | None = None, mentions: list[int] = (),
              thread_id: str | None = None) -> dict:
    body = (body or "").strip()
    if not body:
        raise HTTPException(400, "empty comment")
    async with session() as s:
        people = await members(s, oid())
        if thread_id is not None:
            first = await s.scalar(select(DocComment).where(DocComment.thread_id == thread_id, DocComment.org_id == oid(),
                                                            DocComment.lineage_id == t.lineage_id).limit(1))
            if first is None:
                raise HTTPException(404)
        c = DocComment(thread_id=thread_id or str(uuid.uuid4()), lineage_id=t.lineage_id, org_id=oid(), user_id=person(),
                       body=body[:5000], anchor=None if thread_id else anchor,
                       quote=None if thread_id else ((quote or "")[:1000] or None),
                       mentions=[m for m in dict.fromkeys(mentions) if m in people])
        s.add(c)
        await s.commit()
        await s.refresh(c)
    await _notify(t, c)
    return {"id": c.id, "thread_id": c.thread_id}


async def resolve(t: Thesis, thread_id: str, reopen: bool = False) -> dict:
    async with session() as s:
        n = (await s.execute(text("""UPDATE doc_comments SET resolved_at = :at, resolved_by = :by
            WHERE thread_id = :th AND org_id = :o AND lineage_id = :l"""),
            {"at": None if reopen else datetime.now(timezone.utc), "by": None if reopen else person(), "th": thread_id,
             "o": oid(), "l": t.lineage_id})).rowcount
        await s.commit()
    if not n:
        raise HTTPException(404)
    return {"ok": True}

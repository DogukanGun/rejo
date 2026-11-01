"""Who may see and change a thesis.

  house    written by rejo itself: visible to every company, read-only, forkable
  org      the company's shared thesis: every member sees it; editors and admins change it; viewers read and comment
  private  one person's draft inside their company

The evidence corpus is shared by all companies; only theses, documents and comments are scoped."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import and_, or_

from rejo.auth import can_write, oid, uid
from rejo.db import Thesis

HOUSE_AUTHORS = ("rejo-auto", "rejo-backfill")
# For raw SQL over `theses t`; bind :uid and :oid (vis_params()).
VISIBLE_SQL = ("(t.visibility = 'house' OR (t.visibility = 'private' AND t.user_id = :uid) "
               "OR (t.visibility = 'org' AND t.org_id = :oid))")
# Theses the user works on (not house): their company's and their own drafts.
OURS_SQL = "(t.visibility <> 'house' AND (t.user_id = :uid OR (t.visibility = 'org' AND t.org_id = :oid)))"


def vis_params() -> dict:
    return {"uid": uid(), "oid": oid()}


def visible():
    return or_(Thesis.visibility == "house", and_(Thesis.visibility == "private", Thesis.user_id == uid()),
               and_(Thesis.visibility == "org", Thesis.org_id == oid()))


def can_see(t: Thesis | None) -> bool:
    return t is not None and (t.visibility == "house" or (t.visibility == "private" and t.user_id == uid())
                              or (t.visibility == "org" and t.org_id == oid()))


def ours(t: Thesis | None) -> bool:
    """The user's company's (or their own) thesis, whatever their role."""
    return can_see(t) and t.visibility != "house"


def can_edit(t: Thesis | None) -> bool:
    if t is None or t.visibility == "house":
        return False
    if t.visibility == "private":
        return t.user_id == uid()
    return t.org_id == oid() and can_write()


async def get_visible(s, tid: int) -> Thesis:
    t = await s.get(Thesis, tid)
    if not can_see(t):
        raise HTTPException(404)
    return t


async def get_editable(s, tid: int) -> Thesis:
    t = await get_visible(s, tid)
    if not can_edit(t):
        if t.visibility == "house":
            raise HTTPException(403, "house theses are read-only: copy it into your company to change it")
        raise HTTPException(403, "viewers can read and comment; editing needs the editor role")
    return t


async def get_ours(s, tid: int) -> Thesis:
    t = await get_visible(s, tid)
    if not ours(t):
        raise HTTPException(403, "copy this house thesis into your company first")
    return t

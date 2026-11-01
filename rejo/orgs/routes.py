"""Team management for company admins, and company administration for the platform admin."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import ROLES, oid, role
from rejo.auth.routes import EMAIL_RE, admin_only, forget
from rejo.db import Invite, LoginToken, Membership, Org, Thesis, User, UserSession, get_session
from rejo.orgs import admins, create_org, issue_invite, last_admin

router = APIRouter(tags=["orgs"])
Role = Literal["admin", "editor", "viewer"]


def company_admin(req: Request) -> User | None:
    if role() != "admin":
        raise HTTPException(403, "company admins only")
    return getattr(req.state, "user", None)


# ------------------------------------------------------------------ the company's own team page
@router.get("/team")
async def team(s: AsyncSession = Depends(get_session)):
    o = await s.get(Org, oid())
    rows = (await s.execute(text("""SELECT u.id, u.email, u.name, u.status, u.last_login_at, m.role, m.created_at
        FROM memberships m JOIN users u ON u.id = m.user_id WHERE m.org_id = :o ORDER BY m.role, u.email"""),
        {"o": oid()})).mappings().all()
    theses = await s.scalar(select(func.count()).select_from(Thesis).where(
        Thesis.org_id == oid(), Thesis.visibility == "org", Thesis.superseded_by.is_(None)))
    return {"org": {"id": o.id, "name": o.name, "slug": o.slug, "settings": o.settings or {}} if o else None,
            "role": role(), "members": [dict(r) for r in rows], "theses": theses}


class InviteIn(BaseModel):
    email: str
    name: str | None = Field(None, max_length=120)
    role: Role = "editor"


@router.post("/team/invite")
async def invite(body: InviteIn, me: User | None = Depends(company_admin), s: AsyncSession = Depends(get_session)):
    em = body.email.strip().lower()
    if not EMAIL_RE.match(em):
        raise HTTPException(400, "please enter a valid email")
    u = await s.scalar(select(User).where(func.lower(User.email) == em))
    if u is not None:
        m = await s.scalar(select(Membership).where(Membership.user_id == u.id))
        if m is not None and m.org_id != oid():
            raise HTTPException(409, "this person already belongs to another company")
    else:
        u = User(email=em, name=body.name)
        s.add(u)
        await s.flush()
    u.status = "active"
    m = await s.scalar(select(Membership).where(Membership.user_id == u.id))
    if m is None:
        s.add(Membership(org_id=oid(), user_id=u.id, role=body.role, invited_by=me.id if me else None))
    else:
        m.role = body.role
    await s.commit()
    forget(u.id)
    return {"ok": True, "link": await issue_invite(s, u, oid(), body.role, me)}


class RoleIn(BaseModel):
    role: Role


@router.post("/team/{user_id}/role")
async def set_role(user_id: int, body: RoleIn, _: User | None = Depends(company_admin), s: AsyncSession = Depends(get_session)):
    m = await s.scalar(select(Membership).where(Membership.user_id == user_id, Membership.org_id == oid()))
    if m is None:
        raise HTTPException(404)
    if body.role != "admin" and await last_admin(s, oid(), user_id):
        raise HTTPException(400, "a company needs at least one admin")
    m.role = body.role
    await s.commit()
    forget(user_id)
    return {"ok": True}


@router.delete("/team/{user_id}")
async def remove(user_id: int, _: User | None = Depends(company_admin), s: AsyncSession = Depends(get_session)):
    m = await s.scalar(select(Membership).where(Membership.user_id == user_id, Membership.org_id == oid()))
    if m is None:
        raise HTTPException(404)
    if m.role == "admin" and await admins(s, oid()) <= 1:
        raise HTTPException(400, "a company needs at least one admin")
    await s.delete(m)
    await s.execute(UserSession.__table__.delete().where(UserSession.user_id == user_id))   # signed out everywhere
    await s.commit()
    forget(user_id)
    return {"ok": True}


class SettingsIn(BaseModel):
    four_eyes: bool = False   # a published version must be approved by someone other than its publisher


@router.put("/team/settings")
async def team_settings(body: SettingsIn, _: User | None = Depends(company_admin), s: AsyncSession = Depends(get_session)):
    o = await s.get(Org, oid())
    o.settings = {**(o.settings or {}), "four_eyes": body.four_eyes}
    await s.commit()
    return {"ok": True, "settings": o.settings}


# ------------------------------------------------------------------ platform admin: companies
@router.get("/admin/orgs")
async def orgs(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""SELECT o.id, o.name, o.slug, o.status, o.created_at,
            (SELECT count(*) FROM memberships m WHERE m.org_id = o.id) members,
            (SELECT count(*) FROM theses t WHERE t.org_id = o.id AND t.visibility = 'org' AND t.superseded_by IS NULL) theses
        FROM orgs o ORDER BY o.created_at"""))).mappings().all()
    return [dict(r) for r in rows]


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post("/admin/orgs")
async def new_org(body: OrgIn, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    o = await create_org(s, body.name)
    await s.commit()
    return {"id": o.id, "slug": o.slug}


class ShareIn(BaseModel):
    thesis_ids: list[int]


@router.post("/admin/orgs/{org_id}/share")
async def share(org_id: int, body: ShareIn, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Copy house theses into a company: each becomes the company's own thesis and document."""
    from rejo.thesis import review

    if await s.get(Org, org_id) is None:
        raise HTTPException(404)
    made = [(await review.fork(tid, to="org", org_id=org_id))["thesis_id"] for tid in body.thesis_ids[:50]]
    return {"created": made}


async def place(s: AsyncSession, u: User, *, org_id: int | None, org_name: str | None, role_: str | None) -> Membership:
    """Put an approved user in a company: an existing one (default role editor), or a new one they will administer."""
    m = await s.scalar(select(Membership).where(Membership.user_id == u.id))
    if m is not None:
        return m
    if org_id is not None:
        if await s.get(Org, org_id) is None:
            raise HTTPException(404, "no such company")
        m = Membership(org_id=org_id, user_id=u.id, role=role_ if role_ in ROLES else "editor")
    else:
        o = await create_org(s, org_name or u.firm or u.email.split("@")[-1])
        m = Membership(org_id=o.id, user_id=u.id, role="admin")
    s.add(m)
    await s.flush()
    return m


@router.get("/admin/orgs/{org_id}")
async def org_detail(org_id: int, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    o = await s.get(Org, org_id)
    if o is None:
        raise HTTPException(404)
    members = (await s.execute(text("""SELECT u.id, u.email, u.name, u.status, u.is_admin, u.last_login_at, m.role, m.created_at
        FROM memberships m JOIN users u ON u.id = m.user_id WHERE m.org_id = :o ORDER BY m.role, u.email"""), {"o": org_id})).mappings().all()
    invites = (await s.execute(text("""SELECT i.id, i.user_id, u.email, u.name, i.role, i.status, i.sent_count, i.last_sent_at,
            i.accepted_at, i.created_at
        FROM invites i JOIN users u ON u.id = i.user_id WHERE i.org_id = :o ORDER BY i.created_at DESC LIMIT 100"""),
        {"o": org_id})).mappings().all()
    theses = await s.scalar(select(func.count()).select_from(Thesis).where(
        Thesis.org_id == org_id, Thesis.visibility == "org", Thesis.superseded_by.is_(None)))
    return {"org": {"id": o.id, "name": o.name, "slug": o.slug, "status": o.status, "settings": o.settings or {},
                    "created_at": o.created_at},
            "members": [dict(r) for r in members], "invites": [dict(r) for r in invites], "theses": theses}


class OrgPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    four_eyes: bool | None = None


@router.patch("/admin/orgs/{org_id}")
async def org_update(org_id: int, body: OrgPatch, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    o = await s.get(Org, org_id)
    if o is None:
        raise HTTPException(404)
    if body.name:
        o.name = body.name.strip()
    if body.four_eyes is not None:
        o.settings = {**(o.settings or {}), "four_eyes": body.four_eyes}
    await s.commit()
    forget()
    return {"ok": True}


@router.post("/admin/orgs/{org_id}/members/{user_id}/role")
async def org_member_role(org_id: int, user_id: int, body: RoleIn, _: User = Depends(admin_only),
                          s: AsyncSession = Depends(get_session)):
    m = await s.scalar(select(Membership).where(Membership.user_id == user_id, Membership.org_id == org_id))
    if m is None:
        raise HTTPException(404)
    if body.role != "admin" and await last_admin(s, org_id, user_id):
        raise HTTPException(400, "a company needs at least one admin")
    m.role = body.role
    await s.commit()
    forget(user_id)
    return {"ok": True}


@router.delete("/admin/orgs/{org_id}/members/{user_id}")
async def org_member_remove(org_id: int, user_id: int, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    m = await s.scalar(select(Membership).where(Membership.user_id == user_id, Membership.org_id == org_id))
    if m is None:
        raise HTTPException(404)
    if await last_admin(s, org_id, user_id) and await s.scalar(
            select(func.count()).select_from(Membership).where(Membership.org_id == org_id)) > 1:
        raise HTTPException(400, "a company needs at least one admin; make someone else admin first")
    await s.delete(m)
    await s.execute(UserSession.__table__.delete().where(UserSession.user_id == user_id))
    await s.commit()
    forget(user_id)
    return {"ok": True}


@router.post("/admin/invites/{invite_id}/{action}")
async def invite_action(invite_id: int, action: str, me: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    inv = await s.get(Invite, invite_id)
    if inv is None or action not in ("resend", "revoke"):
        raise HTTPException(404)
    if action == "resend":
        if inv.status != "pending":
            raise HTTPException(400, f"this invite is {inv.status}")
        u = await s.get(User, inv.user_id)
        return {"ok": True, "link": await issue_invite(s, u, inv.org_id, inv.role, me)}
    inv.status = "revoked"
    await s.execute(LoginToken.__table__.delete().where(LoginToken.invite_id == inv.id, LoginToken.used_at.is_(None)))
    u = await s.get(User, inv.user_id)
    if u is not None and u.last_login_at is None:   # never signed in: the seat goes away with the invite
        await s.execute(Membership.__table__.delete().where(Membership.user_id == u.id, Membership.org_id == inv.org_id))
    await s.commit()
    forget(inv.user_id)
    return {"ok": True}


@router.post("/admin/orgs/{org_id}/{action}")
async def org_action(org_id: int, action: str, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    o = await s.get(Org, org_id)
    if o is None or action not in ("disable", "enable"):
        raise HTTPException(404)
    o.status = "disabled" if action == "disable" else "active"
    await s.commit()
    forget()
    return {"ok": True}

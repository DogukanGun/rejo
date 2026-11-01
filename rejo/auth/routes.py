"""Request access -> admin approval -> magic link -> session cookie.

Tokens and session ids are random 32-byte values; only their SHA-256 is stored. Magic links are single-use and expire
after 15 minutes; sessions last `session_days`. Every response to /auth/magic looks the same whether or not the email
has an account, so the endpoint cannot be used to discover who is a user."""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import email
from rejo.config import settings
from rejo.db import AccessRequest, LoginToken, User, UserSession, get_session

router = APIRouter()
COOKIE = "rejo_session"
TOKEN_TTL = timedelta(minutes=15)
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[a-z]{2,}$", re.I)
_hits: dict[str, deque] = defaultdict(deque)


def _h(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _limit(key: str, n: int, per_s: int) -> None:
    q, now = _hits[key], time.monotonic()
    while q and now - q[0] > per_s:
        q.popleft()
    if len(q) >= n:
        raise HTTPException(429, "too many requests, try again later")
    q.append(now)


def _ip(req: Request) -> str:
    return (req.headers.get("x-forwarded-for") or (req.client.host if req.client else "")).split(",")[0].strip()


class AccessIn(BaseModel):
    email: str
    name: str | None = Field(None, max_length=120)
    firm: str | None = Field(None, max_length=160)
    role: str | None = Field(None, max_length=120)
    aum: str | None = Field(None, max_length=60)
    note: str | None = Field(None, max_length=1000)


@router.post("/auth/request")
async def request_access(body: AccessIn, req: Request, s: AsyncSession = Depends(get_session)):
    """Public (called from investrejo.com). Stores the request and acknowledges it."""
    _limit(f"req:{_ip(req)}", 5, 3600)
    em = body.email.strip().lower()
    if not EMAIL_RE.match(em):
        raise HTTPException(400, "please enter a valid email")
    dup = await s.scalar(select(AccessRequest).where(func.lower(AccessRequest.email) == em, AccessRequest.status == "pending"))
    if not dup:
        r = AccessRequest(email=em, name=body.name, firm=body.firm, role=body.role, aum=body.aum, note=body.note, ip=_ip(req))
        s.add(r)
        await s.commit()
        await email.request_received(em)
        await email.notify_admin({"email": em, "name": body.name, "firm": body.firm, "role": body.role, "aum": body.aum, "note": body.note})
    return {"ok": True}


async def issue_link(s: AsyncSession, u: User, first: bool = False) -> str:
    raw = secrets.token_urlsafe(32)
    s.add(LoginToken(hash=_h(raw), user_id=u.id, expires_at=datetime.now(timezone.utc) + TOKEN_TTL))
    await s.commit()
    url = f"{settings().app_url}/api/auth/callback?token={raw}"
    await email.login_link(u.email, url, first)
    return url


class MagicIn(BaseModel):
    email: str


@router.post("/auth/magic")
async def magic(body: MagicIn, req: Request, s: AsyncSession = Depends(get_session)):
    _limit(f"magic:{_ip(req)}", 8, 3600)
    em = body.email.strip().lower()
    u = await s.scalar(select(User).where(func.lower(User.email) == em, User.status == "active"))
    if u:
        _limit(f"magic-user:{u.id}", 4, 900)
        await issue_link(s, u)
    return {"ok": True, "message": "If this email has access, a sign-in link is on its way."}


@router.get("/auth/callback")
async def callback(token: str, req: Request, s: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    t = await s.get(LoginToken, _h(token))
    if not t or t.used_at or t.expires_at < now:
        return RedirectResponse("/login?error=expired", status_code=303)
    u = await s.get(User, t.user_id)
    if not u or u.status != "active":
        return RedirectResponse("/login?error=disabled", status_code=303)
    t.used_at = now
    if t.invite_id:
        from rejo.db import Invite

        inv = await s.get(Invite, t.invite_id)
        if inv is None or inv.status == "revoked":
            await s.commit()
            return RedirectResponse("/login?error=expired", status_code=303)
        if inv.status == "pending":
            inv.status, inv.accepted_at = "accepted", now
    raw = secrets.token_urlsafe(32)
    s.add(UserSession(hash=_h(raw), user_id=u.id, expires_at=now + timedelta(days=settings().session_days),
                      ua=(req.headers.get("user-agent") or "")[:200]))
    u.last_login_at = now
    await s.commit()
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(COOKIE, raw, max_age=settings().session_days * 86400, httponly=True, samesite="lax",
                    secure=settings().app_url.startswith("https"), path="/")
    return resp


@router.post("/auth/logout")
async def logout(req: Request, s: AsyncSession = Depends(get_session)):
    raw = req.cookies.get(COOKIE)
    if raw:
        await s.execute(UserSession.__table__.delete().where(UserSession.hash == _h(raw)))
        await s.commit()
    resp = Response(status_code=204)
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/auth/me")
async def me(req: Request, s: AsyncSession = Depends(get_session)):
    u = req.state.user if hasattr(req.state, "user") else None
    from rejo.auth import oid, role

    if u is None:
        return {"user": None, "auth_required": settings().auth_required,
                "org": {"id": oid(), "name": getattr(req.state, "org_name", None), "role": role()}}
    return {"user": {"id": u.id, "email": u.email, "name": u.name, "firm": u.firm, "is_admin": u.is_admin},
            "org": {"id": oid(), "name": getattr(req.state, "org_name", None), "role": role()},
            "auth_required": settings().auth_required}


# ------------------------------------------------------------------ session resolution (used by the middleware)
_cache: dict[str, tuple[float, User | None]] = {}


async def user_for(raw: str | None, s: AsyncSession) -> User | None:
    if not raw:
        return None
    k = _h(raw)
    hit = _cache.get(k)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    row = (await s.execute(select(User).join(UserSession, UserSession.user_id == User.id)
                           .where(UserSession.hash == k, UserSession.expires_at > datetime.now(timezone.utc),
                                  User.status == "active"))).scalar()
    _cache[k] = (time.monotonic(), row)
    return row


_mcache: dict[int, tuple[float, tuple[int, str, str] | None]] = {}


async def membership_for(u: User | None, s: AsyncSession) -> tuple[int, str, str] | None:
    """(org_id, role, org name) for an active member of an active company; cached for a minute like sessions."""
    from rejo.db import Membership, Org

    if u is None:
        return None
    hit = _mcache.get(u.id)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    row = (await s.execute(select(Membership.org_id, Membership.role, Org.name).join(Org, Org.id == Membership.org_id)
                           .where(Membership.user_id == u.id, Org.status == "active"))).first()
    val = (row[0], row[1], row[2]) if row else None
    _mcache[u.id] = (time.monotonic(), val)
    return val


def forget(user_id: int | None = None) -> None:
    """Drop cached sessions/memberships after a role change, removal or org disable."""
    _cache.clear()
    if user_id is None:
        _mcache.clear()
    else:
        _mcache.pop(user_id, None)


def workspace(u: User | None) -> int:
    """The owner admin works in workspace 0 (all data from before accounts); everyone else in their own."""
    if u is None:
        return 0
    own = settings().owner_email
    return 0 if own and u.email.lower() == own.lower() else u.id


# ------------------------------------------------------------------ admin
def admin_only(req: Request) -> User:
    u = getattr(req.state, "user", None)
    if settings().auth_required and (u is None or not u.is_admin):
        raise HTTPException(403, "admins only")
    return u


@router.get("/admin/requests")
async def list_requests(status: str = "pending", _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    rows = (await s.scalars(select(AccessRequest).where((AccessRequest.status == status) if status != "all" else True)
                            .order_by(AccessRequest.created_at.desc()).limit(300))).all()
    return [{c: getattr(r, c) for c in ("id", "email", "name", "firm", "role", "aum", "note", "status", "created_at", "decided_at")} for r in rows]


class Placement(BaseModel):
    """Where an approved person goes: an existing company (org_id, role) or a new one (org_name, they become its
    admin; default: the firm on the request). share: house theses to copy into a new company."""
    org_id: int | None = None
    org_name: str | None = Field(None, max_length=120)
    role: str | None = None
    share: list[int] = []


@router.post("/admin/requests/{rid}/{decision}")
async def decide(rid: int, decision: str, body: Placement | None = None, me: User = Depends(admin_only),
                 s: AsyncSession = Depends(get_session)):
    if decision not in ("approve", "reject"):
        raise HTTPException(400)
    r = await s.get(AccessRequest, rid)
    if not r:
        raise HTTPException(404)
    r.status, r.decided_at = ("approved" if decision == "approve" else "rejected"), datetime.now(timezone.utc)
    out = {"ok": True}
    if decision == "approve":
        u = await s.scalar(select(User).where(func.lower(User.email) == r.email.lower()))
        if not u:
            u = User(email=r.email.lower(), name=r.name, firm=r.firm, role=r.role)
            s.add(u)
            await s.flush()
        u.status = "active"
        from rejo.orgs.routes import place

        body = body or Placement()
        m = await place(s, u, org_id=body.org_id, org_name=body.org_name or r.firm, role_=body.role)
        await s.commit()
        out["org_id"], out["role"] = m.org_id, m.role
        if body.share and body.org_id is None:
            from rejo.thesis import review

            out["shared"] = [(await review.fork(t, to="org", org_id=m.org_id))["thesis_id"] for t in body.share[:50]]
        from rejo.orgs import issue_invite

        out["link"] = await issue_invite(s, u, m.org_id, m.role, me)   # also emailed; returned so the admin can pass it on
    else:
        await s.commit()
    return out


class UserIn(BaseModel):
    email: str
    name: str | None = None
    firm: str | None = None
    is_admin: bool | None = None   # left as it is when not given (re-adding someone never drops their admin)
    org_id: int | None = None      # an existing company; without it a new company is made (named org_name, else firm)
    org_name: str | None = Field(None, max_length=120)
    role: str | None = None


@router.post("/admin/users")
async def add_user(body: UserIn, me: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    em = body.email.strip().lower()
    if not EMAIL_RE.match(em):
        raise HTTPException(400, "please enter a valid email")
    u = await s.scalar(select(User).where(func.lower(User.email) == em)) or User(email=em)
    u.name, u.firm, u.status = body.name or u.name, body.firm or u.firm, "active"
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    s.add(u)
    await s.flush()
    from rejo.orgs import issue_invite
    from rejo.orgs.routes import place

    m = await place(s, u, org_id=body.org_id, org_name=body.org_name or body.firm, role_=body.role)
    if body.org_id is not None and m.org_id != body.org_id:
        raise HTTPException(409, "this person already belongs to another company; move them instead")
    await s.commit()
    forget(u.id)
    return {"ok": True, "org_id": m.org_id, "role": m.role, "link": await issue_invite(s, u, m.org_id, m.role, me)}


@router.get("/admin/users")
async def list_users(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""SELECT u.id, u.email, u.name, u.firm, u.role, u.status, u.is_admin, u.created_at, u.last_login_at,
        coalesce((SELECT sum(usd) FROM llm_calls c WHERE c.user_id = u.id AND c.created_at > now() - interval '30 days'), 0) usd_30d,
        o.id org_id, o.name org_name, m.role org_role
        FROM users u LEFT JOIN memberships m ON m.user_id = u.id LEFT JOIN orgs o ON o.id = m.org_id
        ORDER BY u.created_at DESC"""))).mappings().all()
    return [dict(r) for r in rows]


class MoveIn(BaseModel):
    org_id: int
    role: str = "editor"


@router.post("/admin/users/{uid_}/move")
async def move_user(uid_: int, body: MoveIn, me: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Move someone to another company (their old membership ends, their sessions stay valid in the new one)."""
    from rejo.db import Membership, Org
    from rejo.orgs import last_admin

    u, o = await s.get(User, uid_), await s.get(Org, body.org_id)
    if u is None or o is None:
        raise HTTPException(404)
    m = await s.scalar(select(Membership).where(Membership.user_id == u.id))
    if m is not None and m.org_id != o.id and await last_admin(s, m.org_id, u.id):
        raise HTTPException(400, "they are the last admin of their company; make someone else admin first")
    role_ = body.role if body.role in ("admin", "editor", "viewer") else "editor"
    if m is None:
        s.add(Membership(org_id=o.id, user_id=u.id, role=role_, invited_by=me.id if me else None))
    else:
        m.org_id, m.role = o.id, role_
    await s.commit()
    forget(u.id)
    return {"ok": True}


class AdminFlagIn(BaseModel):
    is_admin: bool


@router.post("/admin/users/{uid_}/admin")
async def set_platform_admin(uid_: int, body: AdminFlagIn, me: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    u = await s.get(User, uid_)
    if u is None:
        raise HTTPException(404)
    if me is not None and u.id == me.id and not body.is_admin:
        raise HTTPException(400, "you can't remove your own admin access")
    u.is_admin = body.is_admin
    await s.commit()
    forget(u.id)
    return {"ok": True}


@router.post("/admin/users/{uid_}/{action}")
async def user_action(uid_: int, action: str, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    u = await s.get(User, uid_)
    if not u or action not in ("disable", "enable", "link"):
        raise HTTPException(404)
    if action == "link":
        return {"link": await issue_link(s, u)}
    u.status = "disabled" if action == "disable" else "active"
    if action == "disable":
        await s.execute(UserSession.__table__.delete().where(UserSession.user_id == u.id))
    await s.commit()
    forget(u.id)
    return {"ok": True}

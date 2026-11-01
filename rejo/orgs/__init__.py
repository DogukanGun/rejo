"""Companies (tenants): who belongs to which company, with which role, and how a company is set up.

A login belongs to exactly one company. The company admin invites colleagues and sets roles; the platform admin
(rejo staff, users.is_admin) approves access requests into a new or existing company and can seed a company with copies
of house theses, so it starts with documents to work on. Joining by email domain is deliberately not automatic."""

from __future__ import annotations

import re

from sqlalchemy import func, select

from rejo.db import Membership, Org


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "company"


async def create_org(s, name: str) -> Org:
    base = slugify(name)
    slug, n = base, 1
    while await s.scalar(select(Org.id).where(Org.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    o = Org(name=name.strip()[:120] or "Company", slug=slug)
    s.add(o)
    await s.flush()
    return o


async def admins(s, org_id: int) -> int:
    return await s.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == org_id,
                                                                         Membership.role == "admin")) or 0


INVITE_TTL_DAYS = 7


async def last_admin(s, org_id: int, user_id: int) -> bool:
    """True when this user is the company's only admin (it must always keep one)."""
    m = await s.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))
    return m is not None and m.role == "admin" and await admins(s, org_id) <= 1


async def issue_invite(s, u, org_id: int, role: str, by=None) -> str:
    """Invite (or re-invite) a user into a company: one pending invite per user and company, a sign-in link valid for
    7 days, and an email that says who invited them where. Returns the link so an admin can also pass it on by hand."""
    import hashlib
    import secrets
    from datetime import datetime, timedelta, timezone

    from rejo.auth import email
    from rejo.config import settings
    from rejo.db import Invite, LoginToken

    now = datetime.now(timezone.utc)
    inv = await s.scalar(select(Invite).where(Invite.user_id == u.id, Invite.org_id == org_id, Invite.status == "pending"))
    if inv is None:
        inv = Invite(user_id=u.id, org_id=org_id, role=role, invited_by=getattr(by, "id", None), sent_count=0)
        s.add(inv)
        await s.flush()
    inv.role, inv.sent_count, inv.last_sent_at = role, (inv.sent_count or 0) + 1, now
    raw = secrets.token_urlsafe(32)
    s.add(LoginToken(hash=hashlib.sha256(raw.encode()).hexdigest(), user_id=u.id, invite_id=inv.id,
                     expires_at=now + timedelta(days=INVITE_TTL_DAYS)))
    org = await s.get(Org, org_id)
    await s.commit()
    url = f"{settings().app_url}/api/auth/callback?token={raw}"
    await email.invited(u.email, org.name if org else "your company", getattr(by, "name", None) or getattr(by, "email", None), url)
    return url

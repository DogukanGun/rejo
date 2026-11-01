"""The API's front door: who is calling, which workspace they act in, and what they may spend.

- Public paths: /auth/* and /health. Everything else needs a valid session when AUTH_REQUIRED is on.
- The session comes from the `rejo_session` cookie (browser, same origin through the app) or the `x-rejo-session` header
  (the app's server-side fetches forward it).
- Costly actions (anything that starts model work) are limited per user per day; admins are exempt.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from fastapi import Request
from fastapi.responses import JSONResponse

from rejo.auth import HOUSE_ORG, current_org, current_person, current_role, current_user
from rejo.auth.routes import COOKIE, membership_for, user_for, workspace
from rejo.config import settings
from rejo.db import session

PUBLIC = ("/auth/request", "/auth/magic", "/auth/callback", "/auth/logout", "/auth/me", "/health", "/hooks/websub/",
          "/hooks/resend", "/outreach/p/", "/outreach/u/")
COSTLY = [("POST", re.compile(p)) for p in (r"^/theses$", r"^/theses/\d+/revise$", r"^/supply/\d+/research$", r"^/earnings/\d+/prep$",
                                             r"^/notes/rebuild$", r"^/auto/run$", r"^/channel/\d+/run$", r"^/grids?(/|$)", r"^/brief$")]
_used: dict[tuple[int, date], int] = defaultdict(int)


async def gate(request: Request, call_next):
    path = request.url.path
    s = settings()
    raw = request.cookies.get(COOKIE) or request.headers.get("x-rejo-session")
    user, member = None, None
    if raw:
        async with session() as db:
            user = await user_for(raw, db)
            member = await membership_for(user, db)
    request.state.user = user
    request.state.org_name = member[2] if member else None
    if s.auth_required and user is None and not path.startswith(PUBLIC) and request.method != "OPTIONS":
        return JSONResponse({"detail": "sign in required"}, status_code=401)
    # A login works only inside an active company (platform admins keep access to fix things).
    if s.auth_required and user is not None and member is None and not user.is_admin and not path.startswith(PUBLIC):
        return JSONResponse({"detail": "your company access is not active"}, status_code=403)
    if user is not None and not user.is_admin and any(m == request.method and rx.search(path) for m, rx in COSTLY):
        k = (user.id, date.today())
        if _used[k] >= s.user_daily_actions:
            return JSONResponse({"detail": f"daily limit of {s.user_daily_actions} research actions reached"}, status_code=429)
        _used[k] += 1
    tokens = [(current_user, current_user.set(workspace(user))), (current_person, current_person.set(user.id if user else 0))]
    if member is not None:
        tokens += [(current_org, current_org.set(member[0])), (current_role, current_role.set(member[1]))]
    elif user is not None:  # a platform admin without a company: read-only in the house company
        tokens += [(current_org, current_org.set(HOUSE_ORG)), (current_role, current_role.set("viewer"))]
    try:
        return await call_next(request)
    finally:
        for var, tok in tokens:
            var.reset(tok)

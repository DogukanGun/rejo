"""Platform admin over companies: invites that last 7 days and are accepted on first sign-in, placing people in a chosen
company and role, moving them, the last-admin rule, the platform-admin flag, and copying house theses in."""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from rejo.db import Invite, LoginToken, Membership, User, session
from tests.test_orgs import LINKS, auth_on, client, login, world  # noqa: F401  (auth_on is an autouse fixture)


async def _root():
    async with session() as s:
        s.add(User(email="root@rejo.com", is_admin=True))
        await s.commit()
    return await login("root@rejo.com")


async def test_invite_into_chosen_company_lasts_7_days_and_is_accepted():
    w = await world()
    root = await _root()
    try:
        orgs = {o["name"]: o["id"] for o in (await root.get("/admin/orgs")).json()}
        r = (await root.post("/admin/users", json={"email": "nia@alpha.com", "name": "Nia", "org_id": orgs["Alpha Capital"],
                                                   "role": "viewer"})).json()
        assert r["org_id"] == orgs["Alpha Capital"] and r["role"] == "viewer"
        async with session() as s:
            inv = (await s.scalars(select(Invite))).one()
            tok = (await s.scalars(select(LoginToken).where(LoginToken.invite_id == inv.id))).one()
        assert inv.status == "pending" and tok.expires_at - datetime.now(timezone.utc) > timedelta(days=6)
        detail = (await root.get(f"/admin/orgs/{orgs['Alpha Capital']}")).json()
        assert [i["email"] for i in detail["invites"]] == ["nia@alpha.com"]
        assert (await root.post(f"/admin/invites/{inv.id}/resend")).json()["link"]
        async with client() as nia:
            raw = re.search(r"token=([^&]+)", r["link"]).group(1)
            assert (await nia.get(f"/auth/callback?token={raw}")).status_code == 303
        async with session() as s:
            assert (await s.get(Invite, inv.id)).status == "accepted"
        assert w["ana"]
    finally:
        await root.aclose()


async def test_revoked_invite_link_no_longer_works():
    await world()
    root = await _root()
    try:
        orgs = {o["name"]: o["id"] for o in (await root.get("/admin/orgs")).json()}
        link = (await root.post("/admin/users", json={"email": "x@alpha.com", "org_id": orgs["Alpha Capital"]})).json()["link"]
        async with session() as s:
            inv = (await s.scalars(select(Invite))).one()
        assert (await root.post(f"/admin/invites/{inv.id}/revoke")).status_code == 200
        async with client() as x:
            raw = re.search(r"token=([^&]+)", link).group(1)
            assert "error" in (await x.get(f"/auth/callback?token={raw}")).headers["location"]
        async with session() as s:
            assert await s.scalar(select(Membership).join(User, User.id == Membership.user_id).where(User.email == "x@alpha.com")) is None
    finally:
        await root.aclose()


async def test_move_role_last_admin_and_admin_flag():
    w = await world()
    root = await _root()
    try:
        orgs = {o["name"]: o["id"] for o in (await root.get("/admin/orgs")).json()}
        a, b = orgs["Alpha Capital"], orgs["Beta Fund"]
        # bob is Beta's only admin: he can't be demoted, removed or moved away
        assert (await root.post(f"/admin/orgs/{b}/members/{w['bob']}/role", json={"role": "viewer"})).status_code == 400
        assert (await root.post(f"/admin/users/{w['bob']}/move", json={"org_id": a})).status_code == 400
        assert (await root.post(f"/admin/users/{w['ed']}/move", json={"org_id": b, "role": "admin"})).status_code == 200
        assert (await root.post(f"/admin/orgs/{b}/members/{w['bob']}/role", json={"role": "viewer"})).status_code == 200
        detail = (await root.get(f"/admin/orgs/{b}")).json()
        assert {m["email"]: m["role"] for m in detail["members"]} == {"bob@beta.com": "viewer", "ed@alpha.com": "admin"}
        assert (await root.patch(f"/admin/orgs/{b}", json={"name": "Beta Fund LP", "four_eyes": True})).status_code == 200
        detail = (await root.get(f"/admin/orgs/{b}")).json()
        assert detail["org"]["name"] == "Beta Fund LP" and detail["org"]["settings"]["four_eyes"] is True
        # platform admin flag: granted, kept when the person is re-added, and nobody can drop their own
        assert (await root.post(f"/admin/users/{w['vic']}/admin", json={"is_admin": True})).status_code == 200
        await root.post("/admin/users", json={"email": "vic@alpha.com"})
        async with session() as s:
            assert (await s.get(User, w["vic"])).is_admin is True
            me = await s.scalar(select(User).where(User.email == "root@rejo.com"))
        assert (await root.post(f"/admin/users/{me.id}/admin", json={"is_admin": False})).status_code == 400
    finally:
        await root.aclose()


async def test_share_route_reaches_its_handler_and_non_admins_are_refused():
    w = await world()
    root = await _root()
    ana = await login("ana@alpha.com")
    try:
        orgs = {o["name"]: o["id"] for o in (await root.get("/admin/orgs")).json()}
        r = await root.post(f"/admin/orgs/{orgs['Beta Fund']}/share", json={"thesis_ids": [w["house"]]})
        assert r.status_code == 200 and len(r.json()["created"]) == 1
        for method, path in (("get", f"/admin/orgs/{orgs['Alpha Capital']}"), ("patch", f"/admin/orgs/{orgs['Alpha Capital']}"),
                             ("post", f"/admin/users/{w['ed']}/move"), ("post", f"/admin/users/{w['ed']}/admin"),
                             ("post", "/admin/invites/1/resend"), ("delete", f"/admin/orgs/{orgs['Alpha Capital']}/members/{w['ed']}")):
            kw = {"json": {}} if method in ("post", "patch") else {}
            assert (await getattr(ana, method)(path, **kw)).status_code in (403, 422), path
    finally:
        await root.aclose()
        await ana.aclose()

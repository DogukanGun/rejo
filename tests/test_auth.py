"""Accounts: request -> approve -> magic link -> session; the API is closed without a session; one user's book, lens
and watchlists are invisible to another; admin routes are admin-only; links are single-use."""

import re

import httpx
import pytest

from rejo.api.app import app
from rejo.auth import email, routes
from rejo.config import settings
from rejo.db import Entity, User, session

LINKS: list[str] = []


@pytest.fixture(autouse=True)
def auth_on(monkeypatch):
    monkeypatch.setattr(settings(), "auth_required", True)
    monkeypatch.setattr(settings(), "app_url", "http://t")
    monkeypatch.setattr(settings(), "owner_email", "owner@fund.com")
    LINKS.clear()

    async def fake_link(to, url, first):
        LINKS.append(url)
        return True

    async def noop(*a, **k):
        return True

    monkeypatch.setattr(email, "login_link", fake_link)

    async def fake_invite(to, org, who, url):
        LINKS.append(url)
        return True

    monkeypatch.setattr(email, "invited", fake_invite)
    monkeypatch.setattr(email, "request_received", noop)
    monkeypatch.setattr(email, "notify_admin", noop)
    routes._cache.clear()
    routes._hits.clear()


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _login(c: httpx.AsyncClient, em: str) -> None:
    LINKS.clear()
    await c.post("/auth/magic", json={"email": em})
    tok = re.search(r"token=([^&]+)", LINKS[-1]).group(1)
    r = await c.get(f"/auth/callback?token={tok}")
    assert r.status_code == 303 and "rejo_session" in r.cookies
    c.cookies.set("rejo_session", r.cookies["rejo_session"])


async def test_flow_isolation_and_admin():
    async with session() as s:
        s.add_all([User(email="owner@fund.com", is_admin=True), Entity(kind="company", name="Acme", ticker="ACME", in_universe=True)])
        await s.commit()
    async with client() as anon:
        assert (await anon.get("/universe")).status_code == 401                # closed without a session
        assert (await anon.get("/health")).status_code == 200
        assert (await anon.post("/auth/request", json={"email": "ana@hf.com", "name": "Ana", "firm": "HF"})).json()["ok"]
        await anon.post("/auth/magic", json={"email": "ana@hf.com"})
        assert not LINKS                                                       # not approved yet: no link, same answer
    async with client() as owner:
        await _login(owner, "owner@fund.com")
        reqs = (await owner.get("/admin/requests")).json()
        assert [r["email"] for r in reqs] == ["ana@hf.com"]
        r = await owner.post(f"/admin/requests/{reqs[0]['id']}/approve")
        first_link = r.json()["link"]
        await owner.put("/book/positions", json={"csv": "ACME,5,long"})
        await owner.post("/watchlists", json={"name": "Owner list"})
    async with client() as ana:
        tok = re.search(r"token=([^&]+)", first_link).group(1)
        r = await ana.get(f"/auth/callback?token={tok}")
        ana.cookies.set("rejo_session", r.cookies["rejo_session"])
        assert (await ana.get("/universe")).status_code == 200
        r2 = await ana.get(f"/auth/callback?token={tok}")                    # single use
        assert r2.headers["location"].startswith("/login?error")
        assert (await ana.get("/book")).json()["positions"] == []             # the owner's book is invisible
        assert (await ana.get("/watchlists")).json() == []
        assert (await ana.get("/admin/requests")).status_code == 403          # not an admin
        await ana.put("/book/positions", json={"csv": "ACME,2,short"})
        assert [p["side"] for p in (await ana.get("/book")).json()["positions"]] == ["short"]
        me = (await ana.get("/auth/me")).json()["user"]
        assert me["email"] == "ana@hf.com" and not me["is_admin"]
    async with client() as owner:
        await _login(owner, "owner@fund.com")
        assert [p["side"] for p in (await owner.get("/book")).json()["positions"]] == ["long"]


async def test_request_rate_limit():
    async with client() as c:
        for i in range(5):
            assert (await c.post("/auth/request", json={"email": f"x{i}@y.com"})).status_code == 200
        assert (await c.post("/auth/request", json={"email": "z@y.com"})).status_code == 429
        assert (await c.post("/auth/magic", json={"email": "bad"})).status_code == 200


async def test_bad_email_rejected():
    async with client() as c:
        assert (await c.post("/auth/request", json={"email": "not-an-email"})).status_code == 400

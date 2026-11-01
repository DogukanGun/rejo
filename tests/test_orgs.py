"""Companies and their documents: tenant isolation, roles, team admin, copies into a company, document seeding,
publishing back as a proposed version (four-eyes), comments and mentions, collab tokens."""

import re
from datetime import date, datetime, timezone

import httpx
import pytest
from sqlalchemy import select

from rejo.api.app import app
from rejo.auth import current_org, current_person, current_role, current_user, email, routes
from rejo.config import settings
from rejo.db import (Claim, DocComment, Falsifier, Item, Membership, Org, Pillar, Source, Thesis, ThesisClaim, ThesisDoc,
                     User, session)

LINKS: list[str] = []


@pytest.fixture(autouse=True)
def auth_on(monkeypatch):
    monkeypatch.setattr(settings(), "auth_required", True)
    monkeypatch.setattr(settings(), "app_url", "http://t")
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
    monkeypatch.setattr(email, "mentioned", noop)
    routes._cache.clear()
    routes._mcache.clear()
    routes._hits.clear()


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def login(em: str) -> httpx.AsyncClient:
    c = client()
    LINKS.clear()
    await c.post("/auth/magic", json={"email": em})
    tok = re.search(r"token=([^&]+)", LINKS[-1]).group(1)
    r = await c.get(f"/auth/callback?token={tok}")
    c.cookies.set("rejo_session", r.cookies["rejo_session"])
    return c


async def world():
    """Company A (ana admin, ed editor, vic viewer), company B (bob admin); a house thesis; A's shared thesis."""
    async with session() as s:
        a, b = Org(name="Alpha Capital", slug="alpha"), Org(name="Beta Fund", slug="beta")
        s.add_all([a, b])
        await s.flush()
        people = {}
        for key, em, org, role in (("ana", "ana@alpha.com", a, "admin"), ("ed", "ed@alpha.com", a, "editor"),
                                   ("vic", "vic@alpha.com", a, "viewer"), ("bob", "bob@beta.com", b, "admin")):
            u = User(email=em, name=key.capitalize())
            s.add(u)
            await s.flush()
            s.add(Membership(org_id=org.id, user_id=u.id, role=role))
            people[key] = u.id
        s.add(Source(id="t:s", name="Src", channel="Trade press", tier="B"))
        await s.flush()
        it = Item(content_hash="o1", source_id="t:s", title="t", body="Demand for chips held up in Q3, the CEO said.",
                  url="https://x.example/1", published_at=datetime.now(timezone.utc))
        s.add(it)
        await s.flush()
        c = Claim(item_id=it.id, source_id="t:s", text="Chip demand held up in Q3", quote="Demand for chips held up in Q3",
                  quote_start=0, as_of=date.today(), evidence_class="factual",
                  valid_from=date.today())
        s.add(c)
        await s.flush()
        ids = {}
        for key, org, vis in (("house", None, "house"), ("alpha", a.id, "org")):
            t = Thesis(question=key, title=f"{key} thesis", claim="Chips keep growing", stance="long", status="active",
                       p=0.6, p_prior=0.6, user_id=0, org_id=org, visibility=vis, version=1, author="rejo-auto" if vis == "house" else "me",
                       body={"draft": {"mechanism": [{"text": "Demand holds", "claim_ids": [c.id]}], "risks": [], "gaps": ["capex data"]}})
            s.add(t)
            await s.flush()
            t.lineage_id = t.id
            s.add(Pillar(thesis_id=t.id, idx=0, text="Hyperscaler demand stays strong", p_prior=0.6, p=0.62, entity_ids=[]))
            s.add(Falsifier(thesis_id=t.id, description="Orders fall two quarters running", effect="kill_risk"))
            s.add(ThesisClaim(thesis_id=t.id, claim_id=c.id, role="support"))
            ids[key] = t.id
        await s.commit()
        return {**people, **ids, "claim": c.id, "a": a.id, "b": b.id}


async def test_tenant_isolation_and_roles():
    w = await world()
    bob, vic, ed = await login("bob@beta.com"), await login("vic@alpha.com"), await login("ed@alpha.com")
    try:
        for path in (f"/theses/{w['alpha']}", f"/theses/{w['alpha']}/doc", f"/theses/{w['alpha']}/comments",
                     f"/theses/{w['alpha']}/export.json", f"/theses/{w['alpha']}/diff"):
            assert (await bob.get(path)).status_code == 404, path              # another company's thesis does not exist
        assert w["alpha"] not in [t["id"] for t in (await bob.get("/theses")).json()]
        assert w["house"] in [t["id"] for t in (await bob.get("/theses")).json()]   # house theses are for everyone
        assert (await bob.post(f"/theses/{w['alpha']}/comments", json={"body": "hi"})).status_code == 404
        d = (await vic.get(f"/theses/{w['alpha']}/doc")).json()
        assert d["readonly"] is True                                              # viewers read and comment
        assert (await vic.post(f"/theses/{w['alpha']}/publish-doc", json={})).status_code == 403
        assert (await vic.post(f"/theses/{w['alpha']}/comments", json={"body": "Is Q3 really strong?"})).status_code == 200
        assert (await ed.get(f"/theses/{w['alpha']}/doc")).json()["readonly"] is False
        me = (await ed.get("/auth/me")).json()
        assert me["org"]["name"] == "Alpha Capital" and me["org"]["role"] == "editor"
    finally:
        for c in (bob, vic, ed):
            await c.aclose()


async def test_team_admin_invite_role_remove():
    w = await world()
    ana, ed = await login("ana@alpha.com"), await login("ed@alpha.com")
    try:
        assert (await ed.post("/team/invite", json={"email": "new@alpha.com"})).status_code == 403   # admins only
        r = await ana.post("/team/invite", json={"email": "new@alpha.com", "name": "Nia", "role": "viewer"})
        assert r.status_code == 200 and "token=" in r.json()["link"]
        assert (await ana.post("/team/invite", json={"email": "bob@beta.com"})).status_code == 409    # other company
        team = (await ana.get("/team")).json()
        assert {m["email"] for m in team["members"]} == {"ana@alpha.com", "ed@alpha.com", "vic@alpha.com", "new@alpha.com"}
        assert (await ana.post(f"/team/{w['ana']}/role", json={"role": "editor"})).status_code == 400  # last admin
        assert (await ana.post(f"/team/{w['ed']}/role", json={"role": "viewer"})).status_code == 200
        routes._cache.clear()
        assert (await ed.get(f"/theses/{w['alpha']}/doc")).json()["readonly"] is True              # demoted at once
        assert (await ana.delete(f"/team/{w['ed']}")).status_code == 200
        assert (await ed.get("/theses")).status_code == 401                                         # signed out
    finally:
        await ana.aclose()
        await ed.aclose()


async def test_approval_creates_company_and_seeds_house_theses():
    w = await world()
    async with session() as s:
        s.add(User(email="root@rejo.com", is_admin=True))
        await s.commit()
    anon = client()
    await anon.post("/auth/request", json={"email": "gil@gamma.com", "name": "Gil", "firm": "Gamma Partners"})
    root = await login("root@rejo.com")
    try:
        req = (await root.get("/admin/requests")).json()[0]
        r = (await root.post(f"/admin/requests/{req['id']}/approve", json={"share": [w["house"]]})).json()
        async with session() as s:
            o = await s.get(Org, r["org_id"])
            t = await s.get(Thesis, r["shared"][0])
        assert o.name == "Gamma Partners" and r["role"] == "admin"
        assert t.org_id == o.id and t.visibility == "org" and t.body["forked_from"] == w["house"]
    finally:
        await anon.aclose()
        await root.aclose()


async def test_document_seed_publish_and_four_eyes():
    from rejo.docs import publish as pub, tokens

    w = await world()
    ed, ana = await login("ed@alpha.com"), await login("ana@alpha.com")
    try:
        d = (await ed.get(f"/theses/{w['alpha']}/doc")).json()
        seed = d["seed"]
        kinds = [n["type"] for n in seed["content"]]
        assert "pillar" in kinds and "killFact" in kinds and "outcome" in kinds
        assert any(c.get("type") == "citation" for n in seed["content"] for li in n.get("content", [])
                   for p in li.get("content", []) for c in p.get("content", []))
        assert tokens.verify(d["token"], d["doc"])["ro"] is False
        assert tokens.verify(d["token"], "thesis-999") is None                     # bound to its document
        # The team edits the document (as the collab server would store it): new claim, one new pillar, outcome.
        new = {**seed, "content": [n for n in seed["content"]]}
        for i, n in enumerate(new["content"]):
            if n["type"] == "paragraph" and i == 2:
                new["content"][i] = {"type": "paragraph", "content": [{"type": "text", "text": "Chips keep growing into 2027."}]}
            if n["type"] == "outcome":
                new["content"][i] = {**n, "content": [{"type": "text", "text": "Revenue up 20%+ in FY27"}], "attrs": {"by": "2027-12-31"}}
        at = kinds.index("pillar")
        new["content"].insert(at + 1, {"type": "pillar", "attrs": {"p": 0.55}, "content": [{"type": "text", "text": "Supply keeps up"}]})
        async with session() as s:
            (await s.get(ThesisDoc, d["lineage_id"])).json = new
            org = await s.get(Org, w["a"])
            org.settings = {"four_eyes": True}
            await s.commit()
        parsed = pub.parse(new)
        assert parsed["claim"] == "Chips keep growing into 2027." and len(parsed["pillars"]) == 2
        r = (await ed.post(f"/theses/{w['alpha']}/publish-doc", json={"note": "Q3 update"})).json()
        assert r["status"] == "proposed" and r["version"] == 2
        async with session() as s:
            pls = (await s.scalars(select(Pillar).where(Pillar.thesis_id == r["thesis_id"]).order_by(Pillar.idx))).all()
            v = await s.get(Thesis, r["thesis_id"])
        assert [(p.text, p.p) for p in pls] == [("Hyperscaler demand stays strong", 0.62), ("Supply keeps up", 0.55)]
        assert v.outcome == "Revenue up 20%+ in FY27" and str(v.horizon) == "2027-12-31"
        assert (await ed.post(f"/theses/{r['thesis_id']}/approve", json={})).status_code == 403   # four eyes
        assert (await ana.post(f"/theses/{r['thesis_id']}/approve", json={})).status_code == 200
        async with session() as s:
            assert (await s.get(Thesis, w["alpha"])).superseded_by == r["thesis_id"]
    finally:
        await ed.aclose()
        await ana.aclose()


async def test_comments_threads_mentions_and_inbox():
    from rejo.inbox import rank

    w = await world()
    vic, ed = await login("vic@alpha.com"), await login("ed@alpha.com")
    try:
        anchor = {"from": {"type": {"client": 1, "clock": 4}, "assoc": 0}, "to": {"type": {"client": 1, "clock": 9}, "assoc": -1}}
        r = (await vic.post(f"/theses/{w['alpha']}/comments", json={"body": "@Ed is this sourced?", "anchor": anchor,
                                                                     "quote": "Demand holds", "mentions": [w["ed"], w["bob"]]})).json()
        await ed.post(f"/theses/{w['alpha']}/comments/{r['thread_id']}/reply", json={"body": "Yes, C12."})
        th = (await ed.get(f"/theses/{w['alpha']}/comments")).json()["threads"]
        assert len(th) == 1 and [c["author"] for c in th[0]["comments"]] == ["Vic", "Ed"] and th[0]["anchor"] == anchor
        async with session() as s:
            first = await s.scalar(select(DocComment).where(DocComment.thread_id == r["thread_id"]).order_by(DocComment.id))
        assert first.mentions == [w["ed"]]                                        # bob is not in the company
        # Inbox: ed was mentioned; vic got a reply.
        for who, expect in ((w["ed"], "mentioned you"), (w["vic"], "replied")):
            tok = [current_person.set(who), current_org.set(w["a"]), current_role.set("editor"), current_user.set(who)]
            try:
                items = [i for i in await rank.items() if i["kind"] == "comment"]
            finally:
                for var, t in zip((current_person, current_org, current_role, current_user), tok):
                    var.reset(t)
            assert items and expect in items[0]["title"]
        assert (await ed.post(f"/theses/{w['alpha']}/comments/{r['thread_id']}/resolve")).status_code == 200
        assert (await ed.get(f"/theses/{w['alpha']}/comments?resolved=false")).json()["threads"] == []
    finally:
        await vic.aclose()
        await ed.aclose()

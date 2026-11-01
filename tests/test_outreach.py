"""Sales outreach: import is idempotent and never touches a contacted firm; consent-country firms can't be emailed;
suppression, the daily cap and one-click opt-out hold; the Resend webhook is signature-checked and suppresses bounces;
a personal page shows only its own firm."""

import base64
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy import select

from rejo.auth import email
from rejo.config import settings
from rejo.db import OutreachEvent, OutreachMessage, Prospect, Suppression, User, session
from rejo.outreach import importer
from tests.test_orgs import auth_on, client, login  # noqa: F401  (auth_on is an autouse fixture)

SENT: list[dict] = []
ROWS = [
    {"slug": "north-lp", "firm": "North LP", "country": "UK", "priority": "A", "contact_name": "Jane Roe", "contact_title": "CIO",
     "email": "info@north.example", "language": "en", "hook": "shared_supplier", "channel": "email",
     "hook_facts": [{"text": "AVC supplies A, B", "url": "https://src.example/1"}], "subject": "AVC: a shared supplier",
     "body": "Hi Jane,\n\nOne supplier, two of your holdings.\n\nBest,\nD"},
    {"slug": "sued-kg", "firm": "Süd KG", "country": "Germany", "priority": "B", "contact_name": "Max Mustermann",
     "email": None, "language": "de", "hook": "sector", "channel": "linkedin", "hook_facts": [], "subject": "Lieferketten",
     "body": "Hallo Max,\n\nkurz.\n\nBeste Grüße"},
]


@pytest.fixture(autouse=True)
def mail(monkeypatch):
    SENT.clear()
    monkeypatch.setattr(settings(), "resend_webhook_secret", "whsec_" + base64.b64encode(b"k" * 24).decode())
    monkeypatch.setattr(settings(), "sales_daily_cap", 25)

    async def deliver(to, subject, html, text, **kw):
        SENT.append({"to": to, "subject": subject, "html": html, "text": text, **kw})
        return True, f"re_{len(SENT)}"

    monkeypatch.setattr(email, "deliver", deliver)


async def _admin():
    async with session() as s:
        s.add(User(email="root@rejo.com", is_admin=True))
        await s.commit()
    return await login("root@rejo.com")


async def _ids():
    async with session() as s:
        ps = {p.slug: p for p in (await s.scalars(select(Prospect))).all()}
        ms = {m.prospect_id: m.id for m in (await s.scalars(select(OutreachMessage))).all()}
    return ps, ms


async def test_import_is_idempotent_and_keeps_contacted_firms():
    assert await importer.load(ROWS) == {"created": 2, "updated": 0, "kept_contacted": 0}
    async with session() as s:
        p = await s.scalar(select(Prospect).where(Prospect.slug == "north-lp"))
        p.status = "sent"
        await s.commit()
    changed = [dict(ROWS[0], subject="NEW"), ROWS[1]]
    assert await importer.load(changed) == {"created": 0, "updated": 1, "kept_contacted": 1}
    async with session() as s:
        assert (await s.scalar(select(OutreachMessage).where(OutreachMessage.prospect_id == p.id))).subject == "AVC: a shared supplier"


async def test_send_guards_unsubscribe_and_page():
    await importer.load(ROWS)
    ps, ms = await _ids()
    north, sued = ps["north-lp"], ps["sued-kg"]
    root = await _admin()
    try:
        assert (await root.post(f"/admin/sales/messages/{ms[sued.id]}/send")).status_code == 409        # consent country
        assert (await root.post(f"/admin/sales/messages/{ms[north.id]}/test")).json()["to"] == settings().sales_reply_to
        assert (await root.post(f"/admin/sales/messages/{ms[north.id]}/send")).status_code == 200
        mail = SENT[-1]
        assert mail["to"] == "info@north.example" and mail["from_"] == settings().sales_from
        assert mail["reply_to"] == settings().sales_reply_to and "One-Click" in mail["headers"]["List-Unsubscribe-Post"]
        assert f"/v/{north.page_token}" in mail["html"] and f"/outreach/u/{north.page_token}" in mail["text"]
        assert (await root.post(f"/admin/sales/messages/{ms[north.id]}/send")).status_code == 409       # only once
        from datetime import datetime, timedelta, timezone

        async with session() as s:   # a reader arrives later than the mail filter's scan
            (await s.get(OutreachMessage, ms[north.id])).sent_at = datetime.now(timezone.utc) - timedelta(minutes=10)
            await s.commit()
        async with client() as anon:
            pg = (await anon.get(f"/outreach/p/{north.page_token}")).json()
            assert pg["firm"] == "North LP" and pg["first_name"] == "Jane" and "email" not in pg
            assert (await anon.get("/outreach/p/nope")).status_code == 404
            assert (await anon.post(f"/outreach/p/{north.page_token}/event", json={"kind": "page_view"})).status_code == 200
            assert (await anon.post(f"/outreach/p/{north.page_token}/event", json={"kind": "hack"})).status_code == 400
            assert (await anon.get("/admin/sales")).status_code == 401
            assert "Unsubscribe" in (await anon.get(f"/outreach/u/{north.page_token}")).text            # GET only asks
            async with session() as s:
                assert (await s.get(Prospect, north.id)).status == "viewed"
            assert (await anon.post(f"/outreach/u/{north.page_token}")).status_code == 200              # one-click
        async with session() as s:
            assert (await s.get(Prospect, north.id)).status == "opted_out"
            assert await s.get(Suppression, "info@north.example")
        fu = await root.post(f"/admin/sales/{north.id}/follow-up")
        assert fu.status_code == 409                                                                     # never after opt-out
        listing = (await root.get("/admin/sales")).json()
        assert listing["funnel"]["contacted"] == 1 and listing["funnel"]["viewed"] == 1
    finally:
        await root.aclose()


async def test_daily_cap_and_suppressed_domain(monkeypatch):
    await importer.load(ROWS)
    ps, ms = await _ids()
    root = await _admin()
    try:
        async with session() as s:
            s.add(Suppression(value="@north.example", reason="test"))
            await s.commit()
        r = await root.post(f"/admin/sales/messages/{ms[ps['north-lp'].id]}/send")
        assert r.status_code == 409 and "suppression" in r.json()["detail"]
        async with session() as s:
            await s.delete(await s.get(Suppression, "@north.example"))
            await s.commit()
        monkeypatch.setattr(settings(), "sales_daily_cap", 0)
        r = await root.post(f"/admin/sales/messages/{ms[ps['north-lp'].id]}/send")
        assert r.status_code == 409 and "cap" in r.json()["detail"]
        assert not SENT
    finally:
        await root.aclose()


def _signed(body: bytes, secret: str, ts: int | None = None) -> dict:
    sid, ts = "msg_1", str(ts or int(time.time()))
    key = base64.b64decode(secret.split("_", 1)[1])
    sig = base64.b64encode(hmac.new(key, f"{sid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"svix-id": sid, "svix-timestamp": ts, "svix-signature": f"v1,{sig}", "content-type": "application/json"}


async def test_resend_webhook_signature_and_bounce():
    await importer.load(ROWS)
    ps, ms = await _ids()
    root = await _admin()
    try:
        await root.post(f"/admin/sales/messages/{ms[ps['north-lp'].id]}/send")
    finally:
        await root.aclose()
    body = json.dumps({"type": "email.bounced", "data": {"email_id": "re_1"}}).encode()
    async with client() as anon:
        assert (await anon.post("/hooks/resend", content=body, headers={"svix-id": "x", "svix-timestamp": "1",
                                                                        "svix-signature": "v1,bad"})).status_code == 401
        old = _signed(body, settings().resend_webhook_secret, ts=int(time.time()) - 3600)
        assert (await anon.post("/hooks/resend", content=body, headers=old)).status_code == 401           # replayed
        ok = await anon.post("/hooks/resend", content=body, headers=_signed(body, settings().resend_webhook_secret))
        assert ok.status_code == 200
    async with session() as s:
        assert (await s.get(Prospect, ps["north-lp"].id)).status == "bounced"
        assert await s.get(Suppression, "info@north.example")
        assert await s.scalar(select(OutreachEvent).where(OutreachEvent.kind == "bounced"))


async def test_personal_page_supply_map_shows_shared_suppliers_first():
    from rejo.db import Entity, SupplyRelation

    rows = [dict(ROWS[0], holdings=[{"name": "Alpha", "ticker": "AAA", "weight": 5.0}, {"name": "Beta", "ticker": "BBB.L", "weight": 3.0}],
                 holdings_basis="13F as of 2026-06-30")]
    await importer.load(rows)
    async with session() as s:
        a, b, sh, own = (Entity(kind="company", name=n, ticker=t) for n, t in
                         (("Alpha", "AAA"), ("Beta", "BBB"), ("Shared Parts Co", None), ("Own Supplier Co", None)))
        s.add_all([a, b, sh, own])
        await s.flush()
        for buyer, sup in ((a, sh), (b, sh), (a, own)):
            s.add(SupplyRelation(buyer_id=buyer.id, supplier_id=sup.id, relation="supplier", status="verified",
                                 evidence=[{"url": "https://src.example/x"}]))
        await s.commit()
        tok = (await s.scalar(select(Prospect).where(Prospect.slug == "north-lp"))).page_token
    async with client() as anon:
        m = (await anon.get(f"/outreach/p/{tok}/map")).json()
        assert [x["name"] for x in m["holdings"]] == ["Alpha", "Beta"]           # BBB.L matched to BBB
        assert m["suppliers"][0] == {"id": sh.id, "name": "Shared Parts Co", "shared": True}
        assert {x["name"] for x in m["suppliers"]} == {"Shared Parts Co", "Own Supplier Co"} and len(m["links"]) == 3
        await anon.post(f"/outreach/u/{tok}")
        assert (await anon.get(f"/outreach/p/{tok}/map")).status_code == 404        # gone after an opt-out


async def test_schedule_all_queues_only_emailable_firms_and_stop_all_undoes_it():
    third = dict(ROWS[0], slug="gone-ltd", firm="Gone Ltd", email="hi@gone.example")
    await importer.load(ROWS + [third])
    async with session() as s:
        s.add(Suppression(value="hi@gone.example", reason="test"))
        await s.commit()
    root = await _admin()
    try:
        r = (await root.post("/admin/sales/schedule-all", json={})).json()
        assert r["firms"] == ["North LP"]                                   # the consent-country firm is never queued
        assert r["skipped"] == [{"firm": "Gone Ltd", "reason": "this address is on the suppression list"}]
        assert not SENT                                                      # queuing sends nothing
        listing = (await root.get("/admin/sales")).json()["funnel"]
        assert listing["queued"] == 1
        assert (await root.post("/admin/sales/unschedule-all")).json() == {"unscheduled": 1}
        async with session() as s:
            assert (await s.scalar(select(Prospect).where(Prospect.slug == "north-lp"))).status == "draft"
        assert (await root.post("/admin/sales/schedule-all", json={"priority": "C"})).json()["scheduled"] == 0
    finally:
        await root.aclose()


async def test_page_note_is_stored_forwarded_and_marks_reply():
    await importer.load(ROWS)
    ps, _ = await _ids()
    tok = ps["north-lp"].page_token
    async with client() as anon:
        assert (await anon.post(f"/outreach/p/{tok}/note", json={"text": "Look at our ASML", "email": "bad"})).status_code == 400
        assert (await anon.post(f"/outreach/p/{tok}/note", json={"text": "Look at our ASML position", "email": "jane@north.example"})).status_code == 200
        assert (await anon.post("/outreach/p/nope/note", json={"text": "hi there"})).status_code == 404
    assert SENT[-1]["to"] == settings().sales_reply_to and SENT[-1]["reply_to"] == "jane@north.example"
    async with session() as s:
        assert (await s.get(Prospect, ps["north-lp"].id)).status == "replied"
        ev = await s.scalar(select(OutreachEvent).where(OutreachEvent.kind == "message"))
        assert ev.meta["text"] == "Look at our ASML position"


async def test_linkedin_queue_notes_fit_and_marking_moves_firms_along():
    long = dict(ROWS[1], slug="lang", firm="Sehr Lange Vermögensverwaltung und Treuhandgesellschaft mit beschränkter Haftung " * 2)
    await importer.load(ROWS + [long])
    root = await _admin()
    try:
        q = (await root.get("/admin/sales/linkedin-queue")).json()["items"]
        assert {x["firm"] for x in q} == {"Süd KG", long["firm"]}                       # the email firm is not here
        for x in q:
            assert len(x["note"]) <= 300 and x["page_url"] in x["note"] and x["page_url"] in x["message"]
        sued = next(x for x in q if x["firm"] == "Süd KG")
        assert sued["note"].startswith("Guten Tag Max Mustermann,") and "linkedin.com/search" in sued["search_url"]
        assert (await root.patch(f"/admin/sales/{sued['id']}", json={"status": "linkedin_sent"})).status_code == 200
        assert [x["firm"] for x in (await root.get("/admin/sales/linkedin-queue?step=followup")).json()["items"]] == ["Süd KG"]
        await root.patch(f"/admin/sales/{sued['id']}", json={"status": "linkedin_messaged"})
        assert (await root.get("/admin/sales/linkedin-queue?step=followup")).json()["items"] == []
    finally:
        await root.aclose()


async def test_formal_salutation_is_never_guessed_and_can_be_set():
    await importer.load(ROWS)
    root = await _admin()
    try:
        q = {x["firm"]: x for x in (await root.get("/admin/sales/linkedin-queue")).json()["items"]}
        assert q["Süd KG"]["note"].startswith("Guten Tag Max Mustermann,")              # neutral until someone chooses
        assert (await root.patch(f"/admin/sales/{q['Süd KG']['id']}", json={"salutation": "mr"})).status_code == 200
        assert (await root.patch(f"/admin/sales/{q['Süd KG']['id']}", json={"salutation": "sir"})).status_code == 400
        q = {x["firm"]: x for x in (await root.get("/admin/sales/linkedin-queue")).json()["items"]}
        assert q["Süd KG"]["note"].startswith("Sehr geehrter Herr Mustermann,") and len(q["Süd KG"]["note"]) <= 300
        assert q["Süd KG"]["message"].startswith("Sehr geehrter Herr Mustermann,")
    finally:
        await root.aclose()


async def test_pdf_click_right_after_sending_is_a_scan_not_a_reader():
    from datetime import datetime, timedelta, timezone

    await importer.load(ROWS)
    ps, ms = await _ids()
    root = await _admin()
    try:
        await root.post(f"/admin/sales/messages/{ms[ps['north-lp'].id]}/send")
    finally:
        await root.aclose()
    tok = ps["north-lp"].page_token
    async with client() as anon:
        assert (await anon.get(f"/outreach/p/{tok}/pdf")).status_code == 302
        async with session() as s:
            m = await s.get(OutreachMessage, ms[ps["north-lp"].id])
            m.sent_at = datetime.now(timezone.utc) - timedelta(minutes=10)
            await s.commit()
        await anon.get(f"/outreach/p/{tok}/pdf")
    async with session() as s:
        kinds = [e.kind for e in (await s.scalars(select(OutreachEvent).order_by(OutreachEvent.id))).all()]
    assert kinds == ["sent", "link_scan", "pdf_download"]


def test_extra_contacts_get_their_own_row_greeting_and_linkedin_only(tmp_path):
    (tmp_path / "prospects").mkdir()
    (tmp_path / "prospects" / "extra-contacts.csv").write_text(
        "firm,name,role,source,confidence\nNorth LP,Sam Analyst,Equity Analyst,https://north.example/team,current\nNobody Ltd,X Y,PM,u,verify\n")
    base = [dict(ROWS[0], language="en")]
    out = importer._extra_contacts(tmp_path, base)
    assert len(out) == 1 and out[0]["slug"] == "north-lp--sam-analyst"
    assert out[0]["channel"] == "linkedin" and out[0]["email"] is None             # named people: never a guessed address
    assert out[0]["body"].startswith("Hi Sam,") and "One supplier" in out[0]["body"]
    assert "north.example/team" in out[0]["notes"]

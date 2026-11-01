"""Competitor-driven workflow: private workspaces + house theses, the evidence path, relationship quality, thesis
review (proposals, kill-fact dismissal, disputes, diff), evidence confidence vs probability, the inbox, import/export."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from rejo import llm
from rejo.auth import current_user
from rejo.db import (BeliefUpdate, BookPosition, Claim, Entity, EntityLink, Falsifier, Item, Pillar, Source, SupplyRelation,
                     Thesis, ThesisClaim, ThesisEvent, TransmissionEvent, TransmissionImpact, session)
from rejo.supplychain.quality import Party, classify, label

NOW = datetime.now(timezone.utc)


def as_user(u: int):
    return current_user.set(u)


async def world():
    """Two companies (supplier S -> buyer B), a claim about S, theses for users 1 and 2 and a house thesis on B."""
    async with session() as s:
        sup = Entity(kind="company", name="Supplier Co", ticker="SUPP", domain="supplier.com", in_universe=True)
        buy = Entity(kind="company", name="Buyer Inc", ticker="BUYR", domain="buyer.com", cik="123", in_universe=True)
        s.add_all([sup, buy, Source(id="t:news", name="Trade News", channel="Trade press", tier="B")])
        await s.flush()
        it = Item(content_hash="w1", source_id="t:news", kind="article", title="Supplier Co cuts output",
                  body="Supplier Co said it will cut output of server parts by 20% next quarter.", url="https://news.example/1",
                  published_at=NOW)
        s.add(it)
        await s.flush()
        c = Claim(item_id=it.id, source_id="t:news", text="Supplier Co cuts server-part output 20%",
                  quote="Supplier Co said it will cut output of server parts by 20% next quarter", quote_start=0,
                  entities=["Supplier Co"], entity_ids=[sup.id], as_of=date.today(), evidence_class="factual",
                  valid_from=date.today(), decision="act", score=70, status="single_source")
        s.add(c)
        theses = {}
        for key, uid_, vis in (("mine", 1, "private"), ("other", 2, "private"), ("house", 0, "house")):
            t = Thesis(question=key, title=f"{key} thesis on Buyer", claim="Buyer grows", stance="long", status="active",
                       p=0.6, p_prior=0.6, user_id=uid_, visibility=vis, author="rejo-auto" if vis == "house" else "rejo",
                       version=1, body={})
            s.add(t)
            await s.flush()
            t.lineage_id = t.id
            s.add(Pillar(thesis_id=t.id, idx=0, text="Buyer server shipments keep growing", p_prior=0.6, p=0.6,
                         entity_ids=[buy.id]))
            s.add(ThesisClaim(thesis_id=t.id, claim_id=c.id, role="support", note=""))
            theses[key] = t.id
        rel = SupplyRelation(buyer_id=buy.id, supplier_id=sup.id, relation="supplier", status="verified",
                             evidence=[{"url": "https://buyer.com/suppliers.pdf", "quote": "Supplier Co (server parts)",
                                        "source_kind": "supplier_list", "verified": True}],
                             disclosure="direct", disclosed_by=buy.id, last_verified=NOW)
        s.add(rel)
        await s.flush()
        ev = TransmissionEvent(entity_id=sup.id, day=date.today(), kind="claim", nature="supply", shock=-0.05, direction=-1,
                               title="Supplier Co cuts output", claim_id=c.id)
        s.add(ev)
        await s.flush()
        s.add(TransmissionImpact(event_id=ev.id, target_id=buy.id, exposure=0.6, hops=1, link_class="customer",
                                 expected=-0.02, gap=-0.015, status="open", paths=[{"class": "customer", "hops": [{
                                     "from": sup.id, "to": buy.id, "role": "customer", "receipt": {
                                         "url": "https://buyer.com/suppliers.pdf", "quote": "Supplier Co (server parts)",
                                         "disclosure": "direct", "link": f"s{rel.id}"}}]}]))
        s.add(BookPosition(user_id=1, book="main", entity_id=buy.id, side="long", weight=5.0))
        await s.commit()
        return {"sup": sup.id, "buy": buy.id, "claim": c.id, "event": ev.id, "rel": rel.id, **theses}


# --------------------------------------------------------------------------- workspaces
async def test_private_theses_house_visible_and_forkable():
    from rejo.thesis import access, review

    w = await world()
    tok = as_user(1)
    try:
        async with session() as s:
            ids = set((await s.scalars(select(Thesis.id).where(access.visible()))).all())
            assert ids == {w["mine"], w["house"]}                       # never another user's private thesis
            with pytest.raises(HTTPException):
                await access.get_visible(s, w["other"])
            with pytest.raises(HTTPException) as e:
                await access.get_editable(s, w["house"])
            assert e.value.status_code == 403
            assert (await access.get_editable(s, w["mine"])).id == w["mine"]
        f = await review.fork(w["house"])                                   # default: into the company
        p = await review.fork(w["house"], to="private")
        async with session() as s:
            t = await s.get(Thesis, f["thesis_id"])
            assert t.user_id == 1 and t.visibility == "org" and t.org_id == 1 and t.body["forked_from"] == w["house"]
            assert len((await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id))).all()) == 1
            assert (await s.get(Thesis, p["thesis_id"])).visibility == "private"
    finally:
        current_user.reset(tok)


async def test_brief_only_sees_own_and_house_theses():
    from rejo.brief import rank

    w = await world()
    async with session() as s:
        for key in ("mine", "other"):
            s.add(BeliefUpdate(thesis_id=w[key], pillar_id=None, claim_id=w["claim"], direction=1, log_lr=0.3,
                               p_before=0.6, p_after=0.65, thesis_p_before=0.6, thesis_p_after=0.65, rationale="x",
                               source="evidence"))
        await s.commit()
    tok = as_user(1)
    try:
        got = {c["payload"].get("thesis_id") for c in await rank.candidates(NOW - timedelta(days=1)) if c["kind"] == "belief"}
    finally:
        current_user.reset(tok)
    assert w["mine"] in got and w["other"] not in got


# --------------------------------------------------------------------------- path + links
async def test_event_path_reaches_assumption_and_position():
    from rejo.transmission.path import chain, link

    w = await world()
    tok = as_user(1)
    try:
        out = await chain(w["event"])
    finally:
        current_user.reset(tok)
    assert out["excerpt"]["ref"] == f"claim:{w['claim']}" and "20%" in out["excerpt"]["quote"]
    st = out["steps"][0]
    assert st["entity_id"] == w["buy"] and st["hops"][0]["ref"] == f"link:s{w['rel']}"
    assert {a["thesis_id"] for a in st["assumptions"]} == {w["mine"], w["house"]}   # not user 2's
    assert st["position"]["side"] == "long" and st["position"]["effect"] == "hurts"
    assert out["coverage"]["with_receipt_every_hop"] == 1
    lk = await link(f"s{w['rel']}")
    assert lk["disclosure"] == "direct" and lk["label"] == "Disclosed by the buyer" and not lk["stale"]


def test_disclosure_classification():
    b, sp = Party(1, "buyer.com", "123"), Party(2, "supplier.com", None)
    assert classify([{"url": "https://www.sec.gov/Archives/edgar/data/123/000/10k.htm", "verified": True}], b, sp)[0] == "direct"
    assert classify([{"url": "https://ir.supplier.com/customers", "verified": True}], b, sp)[0] == "reverse"
    assert classify([{"url": "https://news.example/x", "verified": True}], b, sp)[0] == "third_party"
    disc, by, evs = classify([{"url": "https://news.example/x", "verified": True},
                              {"url": "https://buyer.com/suppliers", "verified": True}], b, sp)
    assert (disc, by) == ("direct", 1) and evs[0]["disclosure"] == "third_party"
    assert label("inferred") == "Inferred, not a stated relationship"


async def test_disputed_link_leaves_graph_and_xray():
    from rejo.transmission import graph
    from rejo.transmission.path import dispute_link

    w = await world()
    g = await graph.load()
    assert any(o == w["sup"] for o, _, _ in g.neighbours(w["buy"]))
    assert await dispute_link(f"s{w['rel']}", "not a supplier")
    g = await graph.load()
    assert not any(o == w["sup"] for o, _, _ in g.neighbours(w["buy"]))
    async with session() as s:
        assert (await s.get(SupplyRelation, w["rel"])).status == "disputed"


async def test_disclosed_only_graph_drops_inferred_links():
    from rejo.transmission import graph

    w = await world()
    async with session() as s:
        s.add(EntityLink(src=w["sup"], dst=w["buy"], kind="competitor_of", weight=0.5, origin="sector", disclosure="inferred"))
        await s.commit()
    full = await graph.load()
    strict = await graph.load(include_proposed=False, disclosed_only=True)
    assert any(r == "peer" for _, r, _ in full.neighbours(w["buy"]))
    assert not any(r == "peer" for _, r, _ in strict.neighbours(w["buy"]))


# --------------------------------------------------------------------------- review workflow
async def test_dispute_reverses_one_move_and_kill_fact_dismissal_restores_p():
    from rejo.thesis import review

    w = await world()
    async with session() as s:
        pl = await s.scalar(select(Pillar).where(Pillar.thesis_id == w["mine"]))
        pl.p = 0.7
        t = await s.get(Thesis, w["mine"])
        t.p = 0.66
        u = BeliefUpdate(thesis_id=w["mine"], pillar_id=pl.id, claim_id=w["claim"], direction=1, log_lr=0.442,
                         p_before=0.6, p_after=0.7, thesis_p_before=0.6, thesis_p_after=0.66, rationale="x", source="evidence")
        f = Falsifier(thesis_id=w["mine"], description="Buyer shipments fall", effect="kill_risk")
        s.add_all([u, f])
        await s.flush()
        ev = ThesisEvent(thesis_id=w["mine"], falsifier_id=f.id, claim_id=w["claim"], kind="kill_risk", match="metric")
        s.add(ev)
        await s.commit()
        uid_, evid = u.id, ev.id
    tok = as_user(1)
    try:
        r = await review.dispute(uid_, "about the supplier, not the buyer")
        assert abs(r["pillar_p"] - 0.6) < 0.005
        with pytest.raises(HTTPException):
            await review.dispute(uid_)                                   # once only
        from rejo.beliefs.update import apply_kill_fact

        moved = await apply_kill_fact(w["mine"], w["claim"], "kill_risk", "shipments fell")
        out = await review.event(evid, "dismiss", "the print was a one-off")
        assert out["reversed"] == 1 and abs(out["p"] - moved["p_before"]) < 0.005
        hist = await review.history(w["mine"])
        assert {h["action"] for h in hist} == {"dispute", "dismiss"} and all(h["user_id"] == 1 for h in hist)
    finally:
        current_user.reset(tok)
    async with session() as s:
        srcs = sorted((await s.scalars(select(BeliefUpdate.source).where(BeliefUpdate.thesis_id == w["mine"]))).all())
    assert srcs == ["dispute", "evidence", "kill_fact", "review"]          # nothing deleted


async def test_reject_keeps_parent_and_diff_lists_changes():
    from rejo.thesis import diff, review

    w = await world()
    async with session() as s:
        parent = await s.get(Thesis, w["mine"])
        t = Thesis(question="mine", title="mine thesis on Buyer v2", claim="Buyer grows faster", stance="long",
                   status="proposed", p=0.55, p_prior=0.55, user_id=1, visibility="private", version=2,
                   lineage_id=parent.lineage_id, body={"parent_id": parent.id, "cause": {"event_ids": [], "belief_update_ids": []},
                                                       "status_on_approve": "active"})
        s.add(t)
        await s.flush()
        s.add(Pillar(thesis_id=t.id, idx=0, text="Buyer server shipments keep growing", p_prior=0.55, p=0.55, entity_ids=[]))
        s.add(Pillar(thesis_id=t.id, idx=1, text="Supplier capacity cuts do not bind Buyer", p_prior=0.5, p=0.5, entity_ids=[]))
        s.add(ThesisClaim(thesis_id=t.id, claim_id=w["claim"], role="counter", note="supply risk"))
        await s.commit()
        new_id = t.id
    d = await diff.diff(new_id)
    assert d["against"] == w["mine"] and d["fields"]["claim"]["after"] == "Buyer grows faster"
    assert [p["text"] for p in d["pillars"]["added"]] == ["Supplier capacity cuts do not bind Buyer"]
    assert d["claims"]["counter"]["added"][0]["id"] == w["claim"] and d["claims"]["support"]["removed"][0]["id"] == w["claim"]
    tok = as_user(1)
    try:
        await review.reject(new_id, "not convinced")
    finally:
        current_user.reset(tok)
    async with session() as s:
        assert (await s.get(Thesis, w["mine"])).superseded_by is None
        assert (await s.get(Thesis, new_id)).status == "rejected"


async def test_evidence_confidence_is_independent_of_probability():
    from rejo.thesis.confidence import evidence_confidence

    w = await world()
    a = await evidence_confidence(w["mine"])
    async with session() as s:
        (await s.get(Thesis, w["mine"])).p = 0.95
        await s.commit()
    b = await evidence_confidence(w["mine"])
    assert a == b and a["parts"]["n_support"] == 1 and a["label"] in ("thin", "moderate", "strong")


# --------------------------------------------------------------------------- inbox
async def test_inbox_ranks_assumptions_first_and_actions_stick():
    from rejo.inbox import rank

    w = await world()
    async with session() as s:
        pl = await s.scalar(select(Pillar).where(Pillar.thesis_id == w["mine"]))
        u = BeliefUpdate(thesis_id=w["mine"], pillar_id=pl.id, claim_id=w["claim"], direction=-1, log_lr=-0.3,
                         p_before=0.6, p_after=0.53, thesis_p_before=0.6, thesis_p_after=0.55, rationale="weak", source="evidence")
        s.add(u)
        await s.commit()
        upd = u.id
    tok = as_user(1)
    try:
        items = await rank.items()
        kinds = [i["kind"] for i in items]
        assert kinds.index("belief") < kinds.index("gap")
        assert all(i.get("thesis_id") != w["other"] for i in items)
        gap = next(i for i in items if i["kind"] == "gap")
        assert "you are long" in gap["why"]
        bel = next(i for i in items if i["kind"] == "belief" and i["thesis_id"] == w["mine"])
        await rank.act(bel["ref"], "belief", "correct", "not_this_assumption", target={"belief_update_id": upd})
        await rank.act(gap["ref"], "gap", "dismiss")
        refs = {i["ref"] for i in await rank.items()}
        assert bel["ref"] not in refs and gap["ref"] not in refs
    finally:
        current_user.reset(tok)
    async with session() as s:
        assert (await s.scalar(select(BeliefUpdate).where(BeliefUpdate.source == "dispute"))) is not None


# --------------------------------------------------------------------------- import / export
async def test_import_keeps_the_analysts_claim_and_pillars(monkeypatch):
    from rejo.thesis import build, importer
    from rejo.thesis.models import PillarSpec

    w = await world()

    class Fake:
        async def structured(self, *, model, system, user, output, effort, max_tokens):
            return importer.ThesisImport(
                title="Buyer re-rates on server demand", question="Will Buyer's server revenue grow 30% in 2027?",
                claim="Buyer's server revenue grows 30%+ in 2027.", stance="long",
                pillars=[PillarSpec(text="Hyperscaler capex keeps rising", p=0.7),
                         PillarSpec(text="Buyer keeps share in AI servers", p=0.6)],
                outcome="Buyer reports FY2027 server revenue up 30% or more", horizon_months=15), 0.001

    async def fake_build(question, **kw):
        assert "analyst's own thesis" in kw["extra_context"] and kw["user_id"] == 1
        async with session() as s:
            t = Thesis(question=question, title="model title", claim="model claim", stance="long", status="active",
                       p=0.5, p_prior=0.5, user_id=1, visibility="private", version=1, body={"origin": kw.get("origin")})
            s.add(t)
            await s.flush()
            t.lineage_id = t.id
            s.add(Pillar(thesis_id=t.id, idx=0, text="model pillar", p_prior=0.5, p=0.5, entity_ids=[]))
            s.add(ThesisClaim(thesis_id=t.id, claim_id=w["claim"], role="counter", note=""))
            await s.commit()
            return t

    monkeypatch.setattr(build, "build", fake_build)
    llm.set_backend(Fake())
    try:
        doc = "My thesis: Buyer's server revenue will grow over 30% in 2027 as hyperscalers spend more. " * 3
        t = await importer.import_thesis(doc, user_id=1, filename="memo.md")
    finally:
        llm.set_backend(None)
    async with session() as s:
        t = await s.get(Thesis, t.id)
        pls = [p.text for p in (await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id).order_by(Pillar.idx))).all()]
    assert t.claim == "Buyer's server revenue grows 30%+ in 2027." and t.status == "draft" and t.outcome
    assert pls == ["Hyperscaler capex keeps rising", "Buyer keeps share in AI servers"]
    assert importer.text_of("x.txt", ("hello " * 30).encode()).startswith("hello")
    with pytest.raises(HTTPException):
        importer.text_of("x.txt", b"short")


async def test_export_record_round_trips_quotes_and_urls():
    from rejo.thesis.export import FORMAT, record

    w = await world()
    tok = as_user(1)
    try:
        r = await record(w["mine"])
    finally:
        current_user.reset(tok)
    assert r["format"] == FORMAT and r["versions"][0]["probability_kind"] == "assessment"
    c = r["claims"][0]
    assert c["quote"].startswith("Supplier Co said") and c["document"]["url"] == "https://news.example/1"
    import json

    assert json.loads(json.dumps(r, default=str))["thesis_id"] == w["mine"]


async def test_memo_report_audit_and_stable_fingerprint():
    from rejo.db import ThesisReview
    from rejo.thesis.report import report

    w = await world()
    tok = as_user(1)
    try:
        a = await report(w["mine"])
        b = await report(w["mine"])
    finally:
        current_user.reset(tok)
    assert a["audit"]["fingerprint"] == b["audit"]["fingerprint"]           # exporting does not change the evidence
    assert a["receipts"][0]["n"] == 1 and a["receipts"][0]["quote"].startswith("Supplier Co said")
    assert a["audit"]["versions"][0]["version"] == 1 and a["audit"]["evidence"]["cited"] == 1
    async with session() as s:
        logged = (await s.scalars(select(ThesisReview).where(ThesisReview.target == "export"))).all()
    assert len(logged) == 1                                                   # one log row per person per 10 minutes

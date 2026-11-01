"""End-to-end thesis loop with a scripted LLM: ingest -> extract -> score -> thesis -> falsifier fires."""

import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from rejo import llm
from rejo.db import Claim, Falsifier, Source, Thesis, ThesisEvent, session
from rejo.evidence import entities, extract, score
from rejo.evidence.extract import Extraction, XClaim, XEntity
from rejo.fetchers.base import RawItem
from rejo.store.ingest import store_items
from rejo.thesis import build, monitor
from rejo.thesis.models import Audit, Cited, Counter, FalsifierSpec, QueryPlan, Support, ThesisDraft

NOW = datetime.now(timezone.utc)

DOC1 = ("SK hynix says HBM sold out through 2027",
        "SK hynix said on Tuesday that its HBM supply is fully sold out through 2027, and HBM contract prices "
        "rose 12% quarter on quarter as Nvidia demand outstripped capacity.")
DOC2 = ("Micron raises HBM capacity plan",
        "Micron plans to double HBM capacity in 2027, which analysts said could ease the tightness that has "
        "lifted contract prices.")
DOC3 = ("HBM contract prices fall",
        "TrendForce reported that HBM contract prices fell 8% quarter on quarter as new capacity from Micron came online.")


class FakeLLM:
    """Returns canned structured outputs keyed by the requested type and the text it is shown."""

    def __init__(self):
        self.calls = []

    async def structured(self, *, model, system, user, output, effort, max_tokens):
        return self._structured(model, user, output), 0.001

    def _structured(self, model, user, output):
        self.calls.append((output.__name__, model))
        if output is Extraction:
            return self._extract(user)
        if output is QueryPlan:
            return QueryPlan(entities=["SK hynix", "Micron", "NVIDIA", "HBM"], metrics=["hbm_contract_price_qoq"],
                             support_queries=["HBM sold out", "HBM contract prices"], counter_queries=["HBM capacity"])
        if output is ThesisDraft:
            ids = [int(x) for x in re.findall(r"^#(\d+) \|", user, re.M)]
            return ThesisDraft(
                title="HBM tightness persists into 2027", claim="HBM stays supply-constrained through 2027.",
                stance="long",
                mechanism=[Cited(text="Supply is sold out through 2027.", claim_ids=ids[:1]),
                           Cited(text="Made-up step citing nothing real.", claim_ids=[999999])],
                supporting=[Support(claim_id=i, role="supply") for i in ids[:2]],
                counter=[Counter(claim_id=ids[-1], why="capacity additions")],
                risks=[Cited(text="Micron capacity doubles.", claim_ids=ids[-1:])],
                falsifiers=[FalsifierSpec(description="HBM contract prices fall quarter on quarter",
                                          entities=["HBM"], metric="hbm_contract_price_qoq", comparator="<", threshold=0,
                                          effect="kill_risk")],
                priced_in_view="partly", confidence=0.7, gaps=["no hyperscaler order data"])
        if output is Audit:
            return Audit(verdict="sound", unsupported_statements=[], contradicted_by=[], overconfidence=False,
                         adjusted_confidence=0.6, notes="ok")
        raise AssertionError(output)

    def _extract(self, user):
        if "sold out" in user:
            return Extraction(relevant=True, claims=[
                XClaim(text="SK hynix HBM supply is sold out through 2027.",
                       quote="its HBM supply is fully sold out through 2027",
                       entities=[XEntity(name="SK hynix", kind="company"), XEntity(name="HBM", kind="technology")],
                       evidence_class="factual", layers=["L2"]),
                XClaim(text="HBM contract prices rose 12% QoQ.", quote="HBM contract prices rose 12% quarter on quarter",
                       entities=[XEntity(name="HBM", kind="technology")], metric="hbm_contract_price_qoq", value=12,
                       unit="%", direction="up", evidence_class="factual", layers=["L2"]),
                XClaim(text="Hallucinated claim.", quote="this sentence is not in the source at all",
                       entities=[], evidence_class="factual", layers=["L2"]),
            ])
        if "double HBM capacity" in user:
            return Extraction(relevant=True, claims=[XClaim(
                text="Micron plans to double HBM capacity in 2027.", quote="Micron plans to double HBM capacity in 2027",
                entities=[XEntity(name="Micron", kind="company"), XEntity(name="HBM", kind="technology")],
                evidence_class="signal", layers=["L2"])])
        if "fell 8%" in user:
            return Extraction(relevant=True, claims=[XClaim(
                text="HBM contract prices fell 8% QoQ.", quote="HBM contract prices fell 8% quarter on quarter",
                entities=[XEntity(name="HBM", kind="technology")], metric="hbm_contract_price_qoq", value=-8, unit="%",
                direction="down", evidence_class="factual", layers=["L2"])])
        return Extraction(relevant=False, claims=[])


async def _source():
    async with session() as s:
        s.add(Source(id="t:trendforce", name="TrendForce", channel="Research houses", tier="A", layers=["L2"]))
        await s.commit()
        await entities.seed(s)


def _item(title, body, days_ago):
    return RawItem(external_id=title, title=title, body=body, url=f"https://example.test/{abs(hash(title))}",
                   published_at=NOW - timedelta(days=days_ago))


async def test_full_loop():
    fake = FakeLLM()
    llm.set_backend(fake)
    try:
        await _source()
        assert await store_items("t:trendforce", [_item(*DOC1, 3), _item(*DOC2, 2)]) == 2
        # Idempotent: same items again insert nothing.
        assert await store_items("t:trendforce", [_item(*DOC1, 3)]) == 0

        stats = await extract.extract_pending()
        assert stats["claims"] == 3, stats  # the hallucinated quote was rejected
        assert await score.score_pending() == 3
        async with session() as s:
            claims = (await s.scalars(select(Claim))).all()
            assert all(c.score is not None and c.decision for c in claims)
            assert all(c.entity_ids for c in claims)

        t = await build.build("Will HBM stay supply-constrained through 2027?")
        assert t.status == "active"
        assert t.confidence == 0.6  # audit lowered it
        problems = t.body["citation_problems"]
        assert any("999999" in p for p in problems)  # invented citation stripped
        assert ("Audit", "grok-4.5") in fake.calls and ("ThesisDraft", "grok-4.20-reasoning") in fake.calls

        # Old claims do not trigger the thesis's own falsifiers.
        await monitor.run(judge=False)
        async with session() as s:
            assert not (await s.scalars(select(ThesisEvent).where(ThesisEvent.kind == "kill_risk"))).all()
            # Back-date the thesis so tomorrow's evidence is "after" it.
            th = await s.get(Thesis, t.id)
            th.as_of = (NOW - timedelta(days=1)).date()
            await s.commit()

        # New contradicting evidence arrives.
        await store_items("t:trendforce", [_item(*DOC3, 0)])
        await extract.extract_pending()
        await score.score_pending()
        m = await monitor.run(judge=False)
        assert m["triggered"] == 1
        async with session() as s:
            ev = (await s.scalars(select(ThesisEvent).where(ThesisEvent.kind == "kill_risk"))).one()
            assert ev.match == "metric"
            assert (await s.get(Thesis, t.id)).status == "needs_review"
            assert (await s.scalars(select(Falsifier))).one().status == "triggered"

        # An analyst's revision is a proposal: the parent stays live until it is approved. Never deletes.
        t2 = await build.revise(t.id)
        async with session() as s:
            old = await s.get(Thesis, t.id)
            assert t2.status == "proposed" and old.superseded_by is None and not (await s.get(ThesisEvent, ev.id)).reviewed
            assert t2.version == 2 and t2.lineage_id == t.lineage_id
            assert (await s.get(Thesis, t2.id)).body["cause"]["event_ids"] == [ev.id]
        from rejo.thesis import review

        await review.approve(t2.id, "accounts for the price drop")
        async with session() as s:
            old = await s.get(Thesis, t.id)
            assert old.superseded_by == t2.id and old.status == "superseded"
            assert (await s.get(Thesis, t2.id)).status != "proposed"
            assert (await s.get(ThesisEvent, ev.id)).reviewed
    finally:
        llm.set_backend(None)


def test_locate_and_decide():
    assert extract.locate("rose 12%  quarter on\nquarter", DOC1[1]) is not None
    assert extract.locate("rose 13% quarter", DOC1[1]) is None
    assert score.decide(90, "X") == "monitor"
    assert score.decide(90, "A") == "act"
    assert score.decide(10, "A") == "discard"

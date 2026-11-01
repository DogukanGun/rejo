"""Truth machine: numeric receipts, scale errors, corroboration/contradiction, status ladder, reliability."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from rejo.db import Claim, Contradiction, Item, Source, SourceReliability, session
from rejo.evidence.score import decide
from rejo.truth import checks
from rejo.truth.numeric import verify


def test_numeric_receipts():
    assert verify(12, "%", "HBM contract prices rose 12% quarter on quarter").status == "ok"
    assert verify(1.2e9, "USD", "revenue of $1.2 billion in the quarter").status == "ok"
    assert verify(1.2, "USD bn", "revenue of $1.2 billion in the quarter").status == "ok"
    assert verify(4523, "USD", "Total revenue 4,523 4,101").status == "ok"
    # The Perplexity failure: value read at face value from a table reported "in thousands".
    v = verify(4523, "USD", "Total revenue 4,523", context="CONSOLIDATED STATEMENTS (in thousands, except per share)")
    assert v.status == "ok" and v.verified_value == 4523  # matches the quote at face value; scale is noted downstream
    v2 = verify(4_523_000, "USD", "Total revenue 4,523", context="(in thousands)")
    assert v2.status == "ok"
    # Invented number: not in the quote at all.
    assert verify(17.5, "%", "HBM contract prices rose 12% quarter on quarter").status == "mismatch"
    assert verify(-8, "%", "prices fell 8% quarter on quarter").status == "ok"
    # Number words and shown arithmetic are accepted, labelled as derived (tier D).
    assert verify(8, "x", "server CPU revenue to jump eightfold to $60 billion").status == "ok"
    assert verify(4, "x", "whose fortune has quadrupled in three years").status == "ok"
    assert verify(-50, "%", "cache-read pricing is being halved").status == "ok"
    assert verify(15, "B USD", "revenue was $8B from automotive plus $7B from others").status == "derived"
    assert verify(8.7, "x", "it is 6.8-10.6x faster than UVM").status == "derived"
    assert verify(1.4, "x", "deliver 40% more tokens per megawatt").status == "derived"
    assert verify(6.6, "B USD", "one of the largest debt financing deals in Asia").status == "mismatch"


def test_decide_caps_untrusted():
    assert decide(90, "A", "unverified") == "monitor"
    assert decide(90, "A", "contradicted") == "investigate"
    assert decide(90, "A", "verified") == "act"


async def _setup():
    now = datetime.now(timezone.utc)
    async with session() as s:
        for sid, ch in [("t:a", "Trade press"), ("t:b", "Research houses"), ("t:c", "X")]:
            s.add(Source(id=sid, name=sid, channel=ch, tier="U"))
        await s.flush()
        items = []
        for i, sid in enumerate(["t:a", "t:b", "t:c", "t:a"]):
            it = Item(content_hash=f"h{i}", source_id=sid, title=f"t{i}", body="b", url=f"u{i}", published_at=now)
            s.add(it)
            items.append(it)
        await s.flush()
        d = now.date()
        mk = lambda it, sid, v, q: Claim(item_id=it.id, source_id=sid, text=q, quote=q, quote_start=0, entity_ids=[7],
                                         metric="hbm_price_qoq", metric_key="hbm_contract_price", metric_period="qoq",
                                         value=v, unit="%", as_of=d, evidence_class="factual", valid_from=d)
        claims = [mk(items[0], "t:a", 12, "HBM prices rose 12% QoQ"), mk(items[1], "t:b", 12.2, "HBM prices up 12.2% QoQ"),
                  mk(items[2], "t:c", 30, "HBM prices up 30% QoQ"), mk(items[3], "t:a", 25, "HBM prices rose 12% QoQ")]
        s.add_all(claims)
        await s.commit()
        return [c.id for c in claims]


async def test_status_ladder_and_reliability():
    ids = await _setup()
    st = await checks.run()
    assert st["unverified"] == 1  # claim 4: value 25 is not in its quote
    async with session() as s:
        c = {x.id: x for x in (await s.scalars(select(Claim))).all()}
        assert c[ids[3]].status == "unverified"
        assert c[ids[0]].status == "contradicted" and c[ids[1]].status == "contradicted"  # 12 vs 30 (t:c disagrees)
        assert c[ids[2]].status == "contradicted"
        pairs = (await s.scalars(select(Contradiction))).all()
        assert len(pairs) >= 2
        rel = {r.source_id: r for r in (await s.scalars(select(SourceReliability))).all()}
        assert rel["t:a"].unverified == 1 and rel["t:a"].reliability < 0.5


def test_comparability_and_scale():
    from rejo.db import Claim
    from rejo.truth.checks import canonical_value, comparable

    mk = lambda t, u="USD": Claim(text=t, unit=u)
    assert canonical_value(70, "bn USD") == 7e10 == canonical_value(7e10, "USD")
    assert not comparable(mk("OpenAI annualized net revenue was $30B"), mk("OpenAI annualized gross revenue $40B"))
    assert not comparable(mk("OpenAI expects to reach $70bn"), mk("OpenAI annualized revenue was $50B"))
    assert not comparable(mk("price $0.10 per M tokens", "USD"), mk("costs 75% less", "%"))
    assert comparable(mk("OpenAI annualized revenue is $50 billion"), mk("OpenAI hits $70 billion run rate"))
    assert not comparable(mk("TSMC Q3 revenue NT$990B"), mk("TSMC first half revenue NT$1.8T"))
    assert canonical_value(3_898_730, "NT$ million") == 3_898_730e6

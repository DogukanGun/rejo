"""Ripple radar: propagation signs, lead-lag recovery, filing-diff section extraction."""

import random
from datetime import datetime, timezone

from sqlalchemy import select

from rejo.db import Claim, Entity, EntityLink, Item, Ripple, Source, session
from rejo.ripple import filingdiff, leadlag, links, propagate


def test_expected_sign_rules():
    mk = lambda t, d, m=None: Claim(text=t, direction=d, metric_key=m)
    # customer capex up -> good for its supplier
    assert propagate.expected_sign(mk("Microsoft raises AI capex guidance", "up", "capex"), "supplier_of", False)[0] == 1
    # supplier (HBM) price up -> cost for the customer
    assert propagate.expected_sign(mk("HBM contract prices rose 12%", "up", "hbm_contract_price"), "supplier_of", True)[0] == -1
    # supplier capacity up -> more availability for the customer
    assert propagate.expected_sign(mk("SK hynix expands HBM capacity", "up", "capacity"), "supplier_of", True)[0] == 1
    # competitor gains share -> bad for the other
    assert propagate.expected_sign(mk("AMD gains datacenter GPU share", "up"), "competitor_of", True)[0] == -1
    assert propagate.expected_sign(mk("x", None), "peer", True)[0] == 0
    assert not propagate.SUPPLY.search("cuOpt speedups of 10x for supply chain optimization in production data")
    assert propagate.MARKET.search("Samsung stock fell 2.4% on the day")


def test_leadlag_recovers_planted_lag():
    random.seed(7)
    a = [random.gauss(0, 0.02) for _ in range(250)]
    b = [0.0, 0.0] + [0.8 * a[i] + random.gauss(0, 0.004) for i in range(248)]  # b follows a by 2 days
    xc = leadlag.xcorr(a, b)
    assert max(range(1, 6), key=lambda k: xc[k]) == 2 and xc[2] > 0.8


def test_filing_diff_finds_new_risk():
    old = ("Item 1A. Risk Factors. Our business depends on a limited number of customers for most of our revenue. "
           "Supply of advanced packaging capacity could constrain our shipments in future periods. "
           "Item 1B. Unresolved Staff Comments. None.")
    new = old.replace("Item 1B.", "New export controls on high bandwidth memory to China may materially reduce our revenue next year. Item 1B.")
    sim, added, removed = filingdiff.diff(filingdiff.sentences(filingdiff.risk_section(old)), filingdiff.sentences(filingdiff.risk_section(new)))
    assert any("export controls" in a for a in added) and not removed and sim < 1


async def test_propagation_end_to_end():
    async with session() as s:
        for name, tk in (("NVIDIA", "NVDA"), ("SK hynix", None)):
            s.add(Entity(kind="company", name=name, ticker=tk))
        s.add(Source(id="t:s", name="t", channel="Trade press", tier="A"))
        await s.commit()
    n = await links.seed()
    assert n > 50
    async with session() as s:
        nv = await s.scalar(select(Entity.id).where(Entity.name == "NVIDIA"))
        hy = await s.scalar(select(Entity.id).where(Entity.name == "SK hynix"))
        assert await s.scalar(select(EntityLink.id).where(EntityLink.src == hy, EntityLink.dst == nv, EntityLink.kind == "supplier_of"))
        it = Item(content_hash="x", source_id="t:s", title="t", body="b", url="u", published_at=datetime.now(timezone.utc))
        s.add(it)
        await s.flush()
        d = datetime.now(timezone.utc).date()
        c = Claim(item_id=it.id, source_id="t:s", text="SK hynix HBM contract prices rose 12%", quote="q", quote_start=0,
                  entity_ids=[hy], metric_key="hbm_contract_price", direction="up", as_of=d, evidence_class="factual",
                  valid_from=d, score=80, decision="act", status="verified")
        s.add(c)
        await s.commit()
        cid = c.id
    out = await propagate.run([cid])
    hit = [r for r in out if r["to_entity"] == nv]
    assert hit and hit[0]["sign"] == -1  # HBM price up is a cost for NVIDIA
    assert await propagate.run([cid]) == []  # idempotent

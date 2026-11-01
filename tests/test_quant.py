"""Numbers layer: YTD -> quarters, derived ratios, receipts as verified claims, and a kill fact firing on a reported number."""

from datetime import date, timedelta

from sqlalchemy import select

from rejo.db import Claim, Entity, Falsifier, Fundamental, Item, Thesis, ThesisEvent, session
from rejo.quant import derive, publish, sec
from rejo.thesis import monitor


def test_quarterize_differences_ytd_and_keeps_restatements():
    facts = [  # fiscal year starting 2026-01-01: Q1 direct, then 6- and 9-month YTD, then a restated Q1
        {"start": "2026-01-01", "end": "2026-03-31", "val": 10, "filed": "2026-04-20", "form": "10-Q", "accn": "a", "fy": 2026, "fp": "Q1"},
        {"start": "2026-01-01", "end": "2026-06-30", "val": 25, "filed": "2026-07-20", "form": "10-Q", "accn": "b", "fy": 2026, "fp": "Q2"},
        {"start": "2026-01-01", "end": "2026-09-30", "val": 45, "filed": "2026-10-20", "form": "10-Q", "accn": "c", "fy": 2026, "fp": "Q3"},
        {"start": "2026-01-01", "end": "2026-03-31", "val": 11, "filed": "2027-04-20", "form": "10-Q", "accn": "d", "fy": 2027, "fp": "Q1"},
    ]
    q = sec.quarterize(facts, "flow")
    assert q["2026-03-31"]["value"] == 11 and q["2026-03-31"]["fiscal"] == "FY2026 Q1"  # restated value, original label
    # Differences use the latest-filed values throughout (here the restated Q1), so vintages never mix.
    assert q["2026-06-30"]["value"] == 14 and q["2026-09-30"]["value"] == 20


def test_derive_margins_and_growth():
    d = derive.derive({"revenue": {"2025-06-30": 50.0, "2026-03-31": 80.0, "2026-06-30": 100.0}, "gross_profit": {"2026-06-30": 75.0},
                       "capex": {"2026-06-30": 5.0}, "operating_cash_flow": {"2026-06-30": 30.0}})
    assert d["gross_margin"]["2026-06-30"] == 0.75 and d["revenue_growth"]["2026-06-30"] == 1.0
    assert abs(d["revenue_growth_qoq"]["2026-06-30"] - 0.25) < 1e-9 and d["fcf"]["2026-06-30"] == 25.0


async def test_reported_quarter_is_a_verified_claim_and_fires_a_kill_fact():
    end = date.today() - timedelta(days=30)
    prev = end - timedelta(days=364)
    async with session() as s:
        e = Entity(kind="company", name="Acme Chips", ticker="ACME")
        s.add(e)
        await s.flush()
        t = Thesis(question="q", title="Acme margins hold", claim="c", status="active", p=0.6, p_prior=0.6,
                   as_of=date.today() - timedelta(days=60))
        s.add(t)
        await s.flush()
        s.add(Falsifier(thesis_id=t.id, description="Acme gross margin falls below 60%", entities=["Acme Chips"],
                        entity_ids=[e.id], metric="gross_margin", comparator="<", threshold=0.6, effect="kill_risk"))
        await s.commit()
        eid, tid = e.id, t.id
    filed = (date.today() - timedelta(days=2)).isoformat()
    series = {"revenue": {"unit": "USD", "quarters": {
        prev.isoformat(): {"value": 80e9, "filed": filed, "accn": "x", "fiscal": "FY2025 Q2"},
        end.isoformat(): {"value": 100e9, "filed": filed, "accn": "y", "fiscal": "FY2026 Q2"}}},
        "gross_profit": {"unit": "USD", "quarters": {end.isoformat(): {"value": 55e9, "filed": filed, "accn": "y", "fiscal": "FY2026 Q2"}}}}
    q = {m: {k: v["value"] for k, v in x["quarters"].items()} for m, x in series.items()}
    new = await publish.store_quarters("ACME", series, derive.derive(q), "sec-xbrl", cik=123)
    assert new
    async with session() as s:
        gm = await s.scalar(select(Claim).where(Claim.metric == "gross_margin", Claim.entity_ids.contains([eid])))
        assert gm.status == "verified" and abs(gm.value - 0.55) < 1e-9
        item = await s.get(Item, gm.item_id)
        assert item.body[gm.quote_start: gm.quote_start + len(gm.quote)] == gm.quote  # the receipt is in its fact sheet
        assert await s.scalar(select(Fundamental).where(Fundamental.ticker == "ACME", Fundamental.metric_key == "revenue_growth"))
    # Idempotent: the same numbers publish nothing new.
    assert await publish.store_quarters("ACME", series, derive.derive(q), "sec-xbrl", cik=123) == []
    from rejo.evidence import score

    await score.score_pending()  # the refresh scores new readings before the monitor sees them
    await monitor.run(judge=False)
    async with session() as s:
        ev = (await s.scalars(select(ThesisEvent).where(ThesisEvent.thesis_id == tid, ThesisEvent.kind == "kill_risk"))).all()
        assert any(e.match == "metric" for e in ev)
        assert (await s.get(Falsifier, ev[0].falsifier_id)).status == "triggered"

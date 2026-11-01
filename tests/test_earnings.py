"""Earnings prep: scenario probabilities use the belief arithmetic; the memo may only cite numbered inputs;
the post-mortem scores the print against the consensus frozen before it."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from rejo import llm
from rejo.beliefs.update import log_lr, logit, sigmoid
from rejo.db import EarningsPrep, Entity, Fundamental, MarketSnapshot, Pillar, Thesis, session
from rejo.earnings import postmortem, prep


def test_scenario_matches_belief_arithmetic():
    pillars = [{"p": 0.6, "p_prior": 0.6, "names_company": True, "sign": 1},
               {"p": 0.5, "p_prior": 0.5, "names_company": False, "sign": 1}]
    lr = log_lr(*prep.PRINT_STRENGTH)
    deltas = [lr, 0.0]
    want = sigmoid(logit(0.55) + sum(deltas) / 2 + 0.5 * min(deltas))
    assert abs(prep.scenario(0.55, pillars, +1) - round(want, 4)) < 1e-4
    assert prep.scenario(0.55, pillars, -1) < 0.55 < prep.scenario(0.55, pillars, +1)


def test_verdict():
    assert postmortem.verdict(105, 100) == "beat" and postmortem.verdict(95, 100) == "miss"
    assert postmortem.verdict(100.4, 100) == "in line" and postmortem.verdict(1, None) is None


class MemoLLM:
    async def structured(self, *, model, system, user, output, effort, max_tokens):
        return output(bar="Consensus wants 10.0B [D1].", bar_refs=["D1", "D99"],
                      listen_for=[{"item": "Data-center mix", "why": "pillar 1", "refs": ["D99"]},
                                  {"item": "EPS revisions", "why": "kill fact", "refs": ["D2", "D42"]}],
                      beat_means="p up", miss_means="p down"), 0.001


async def _world():
    rd = date.today() + timedelta(days=2)
    async with session() as s:
        e = Entity(kind="company", name="Acme Chips", ticker="ACME", in_universe=True)
        s.add(e)
        await s.flush()
        s.add(MarketSnapshot(ticker="ACME", day=date.today(), data={
            "next_earnings": rd.isoformat(),
            "consensus": {"0q": {"revenue_avg": 10e9, "revenue_low": 9e9, "revenue_high": 11e9, "revenue_growth": 0.25, "eps_avg": 1.5,
                                 "eps_rev_30d": 0.02, "n": 20}}}))
        t = Thesis(question="q", title="Acme wins", stance="long", status="active", p=0.6, p_prior=0.55)
        s.add(t)
        await s.flush()
        s.add(Pillar(thesis_id=t.id, idx=0, text="Acme revenue keeps compounding", p_prior=0.55, p=0.6, entity_ids=[e.id]))
        await s.commit()
        return e.id, t.id, rd


async def test_prep_memo_cites_only_inputs_and_postmortem_scores_it():
    eid, tid, rd = await _world()
    llm.set_backend(MemoLLM())
    try:
        out = await prep.build(eid, "pre")
    finally:
        llm.set_backend(None)
    m = out["memo"]
    assert m["bar_refs"] == ["D1"]
    assert [x["item"] for x in m["listen_for"]] == ["EPS revisions"] and m["listen_for"][0]["refs"] == ["D2"]
    th = out["theses"][0]
    assert th["id"] == tid and th["p_if_beat"] > th["p"] > th["p_if_miss"]

    # The print lands: revenue 10.6B for the quarter, filed on the report date.
    async with session() as s:
        await s.execute(EarningsPrep.__table__.update().values(report_date=date.today() - timedelta(days=1)))
        end = date.today() - timedelta(days=40)
        s.add(Fundamental(entity_id=eid, ticker="ACME", metric_key="revenue", period_end=end, period="Q", value=10.6e9, unit="USD",
                          source="sec-xbrl", filed=date.today() - timedelta(days=1)))
        await s.commit()
    r = await postmortem.run()
    assert r["written"] == 1
    async with session() as s:
        post = (await s.scalars(select(EarningsPrep).where(EarningsPrep.stage == "post"))).one().data["post"]
    assert post["verdict_consensus"] == "beat" and abs(post["vs_consensus"] - 0.06) < 1e-9

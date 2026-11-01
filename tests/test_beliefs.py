"""Belief ledger: capped log-odds updates move p the right way; kill facts; drift; decisions; resolution + calibration."""

import math
from datetime import timedelta

from sqlalchemy import select

from rejo import llm
from rejo.beliefs import ledger, update
from rejo.db import BeliefUpdate, Pillar, Thesis, session
from rejo.evidence import extract, score
from rejo.store.ingest import store_items
from rejo.thesis import build
from rejo.thesis.models import PillarCheck, PillarSpec, ThesisDraft
from tests.test_loop import DOC1, DOC2, DOC3, NOW, FakeLLM, _item, _source


class BeliefLLM(FakeLLM):
    def _structured(self, model, user, output):
        if output is PillarCheck:
            contra = "fell" in user
            return PillarCheck(bears_on_it=True, direction="contradicts" if contra else "supports", strength="strong",
                               explanation="test")
        r = super()._structured(model, user, output)
        if output is ThesisDraft:
            r = r.model_copy(update={"probability": 0.65, "horizon_months": 12, "pillars": [
                PillarSpec(text="HBM contract prices keep rising quarter on quarter", p=0.7, entities=["HBM"],
                           metric="hbm_contract_price_qoq"),
                PillarSpec(text="SK hynix HBM capacity stays sold out", p=0.75, entities=["SK hynix"])]})
        return r


def test_log_lr_is_capped_and_signed():
    assert update.log_lr("strong", 100, "verified", 1.0) <= math.log(3) + 1e-9
    assert update.log_lr("weak", 50, "contradicted", 0.2) < update.log_lr("strong", 90, "verified", 0.9)
    assert 0.02 <= update.clamp(1.5) <= 0.98


async def test_evidence_moves_belief_and_ledger_tools():
    llm.set_backend(BeliefLLM())
    try:
        await _source()
        await store_items("t:trendforce", [_item(*DOC1, 3), _item(*DOC2, 2)])
        await extract.extract_pending()
        await score.score_pending()
        t = await build.build("Will HBM stay supply-constrained through 2027?")
        async with session() as s:
            th = await s.get(Thesis, t.id)
            assert th.p == th.p_prior and 0.5 < th.p < 0.9
            pillars = (await s.scalars(select(Pillar).where(Pillar.thesis_id == t.id))).all()
            assert len(pillars) == 2
            th.as_of = (NOW - timedelta(days=1)).date()
            await s.commit()
        p0 = th.p

        await store_items("t:trendforce", [_item(*DOC3, 0)])  # "HBM contract prices fell 8%"
        ex = await extract.extract_pending()
        await score.score_pending()
        async with session() as s:
            from rejo.db import Claim
            new_ids = (await s.scalars(select(Claim.id).order_by(Claim.id.desc()).limit(ex["claims"]))).all()
        st = await update.apply(list(new_ids))
        assert st["updates"] >= 1
        async with session() as s:
            th = await s.get(Thesis, t.id)
            assert th.p < p0, "contradicting evidence must lower the thesis probability"
            u = (await s.scalars(select(BeliefUpdate))).first()
            assert u.direction == -1 and u.p_after < u.p_before
        # idempotent
        assert (await update.apply(list(new_ids)))["updates"] == 0

        moved = await update.apply_kill_fact(t.id, new_ids[0], "kill_risk", "metric")
        assert moved and moved["p_after"] < moved["p_before"]

        tl = await ledger.timeline(t.id)
        assert len(tl["points"]) >= 3 and tl["points"][-1]["p"] == moved["p_after"]

        await ledger.record_decision(t.id, "open", None, size_pct=3, price=100.0)
        await ledger.record_decision(t.id, "close", None, price=90.0)
        rep = await ledger.decisions_report(t.id)
        assert [r["action"] for r in rep] == ["open", "close"]

        memo = await ledger.memo(t.id)
        assert "## Pillars" in memo and "[C" in memo and "Kill facts" in memo

        res = await ledger.resolve(t.id, "wrong", narrative=False)
        assert res["brier_initial"] == round((p0 - 0) ** 2, 4) or res["brier_initial"] > 0
        cal = await ledger.calibration()
        assert "rejo" not in cal and cal["_excluded_no_outcome"]["n"] == 1   # no defined outcome: not calibratable
        async with session() as s:
            (await s.get(Thesis, t.id)).outcome = "HBM contract prices still rising QoQ in 4Q27"
            await s.commit()
        cal = await ledger.calibration()
        assert cal["rejo"]["n"] == 1
    finally:
        llm.set_backend(None)

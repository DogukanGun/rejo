"""Autonomous thesis engine: evidence gates, coverage, daily cap, budget stop, dismiss memory, blind-replay backfill."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from rejo import llm
from rejo.autothesis import backfill, question, readiness, run
from rejo.config import settings
from rejo.db import (AutoCandidate, Claim, Entity, Item, Pillar, Resolution, Source, Thesis, ThesisClaim, session)
from rejo.thesis.models import PillarCheck
from tests.test_loop import FakeLLM

NOW = datetime.now(timezone.utc)


class AutoLLM(FakeLLM):
    def _structured(self, model, user, output):
        if output is question.ThesisQuestion:
            self.calls.append((output.__name__, model))
            topic = user.split("\n", 1)[0]
            return question.ThesisQuestion(worth_writing=True, why_now="prices accelerating",
                                           question=f"Will {topic} drive HBM contract prices higher through 2027?")
        if output is PillarCheck:
            return PillarCheck(bears_on_it=True, direction="supports", strength="strong", explanation="t")
        return super()._structured(model, user, output)


async def _world(days_ago: int = 1) -> dict[str, int]:
    """Entity A: 14 strong claims from 7 sources (ready). Entity B: 20 from one source (a flood, not evidence)."""
    d = (NOW - timedelta(days=days_ago)).date()
    async with session() as s:
        a, b = Entity(kind="company", name="Acme Memory"), Entity(kind="company", name="Floodco")
        s.add_all([a, b] + [Source(id=f"t:s{i}", name=f"src{i}", channel="Trade press", tier="A" if i < 2 else "B")
                            for i in range(8)])
        await s.flush()
        it = {}
        for i in range(8):
            it[i] = Item(content_hash=f"h{i}", source_id=f"t:s{i}", title="t", body="b", url=f"u{i}", published_at=NOW)
            s.add(it[i])
        await s.flush()
        for k in range(14):
            i = k % 7
            s.add(Claim(item_id=it[i].id, source_id=f"t:s{i}", text=f"Acme Memory HBM contract prices rose {k}%",
                        quote="q", quote_start=0, entity_ids=[a.id], as_of=d, evidence_class="factual", valid_from=d,
                        score=75, decision="act", status="verified" if k < 4 else "single_source"))
        for k in range(20):
            s.add(Claim(item_id=it[7].id, source_id="t:s7", text=f"Floodco says it is great {k}", quote="q",
                        quote_start=0, entity_ids=[b.id], as_of=d, evidence_class="opinion", valid_from=d,
                        score=70, decision="act", status="single_source"))
        await s.commit()
        return {"a": a.id, "b": b.id}


async def test_gates_independence_and_coverage():
    ids = await _world()
    ts = {t.key: t for t in await readiness.topics()}
    a, b = ts[f"entity:{ids['a']}"], ts[f"entity:{ids['b']}"]
    assert a.state == "ready", a.reason
    assert b.state == "watching" and "sources" in b.reason and "independence" in b.reason
    # A live thesis that already holds a quarter of A's evidence covers it.
    async with session() as s:
        t = Thesis(question="q", title="Acme", claim="c", status="active", p=0.5, p_prior=0.5)
        s.add(t)
        await s.flush()
        for cid in a.claim_ids[:5]:
            s.add(ThesisClaim(thesis_id=t.id, claim_id=cid, role="support"))
        await s.commit()
    ts = {t.key: t for t in await readiness.topics()}
    assert ts[f"entity:{ids['a']}"].state == "covered"


async def test_tick_builds_within_cap_and_dismiss_mutes(monkeypatch):
    ids = await _world()
    llm.set_backend(AutoLLM())
    monkeypatch.setattr(settings(), "auto_thesis_per_day", 1)
    try:
        res = await run.tick()
        assert len(res["built"]) == 1, res
        tid = res["built"][0]["thesis_id"]
        async with session() as s:
            t = await s.get(Thesis, tid)
            assert t.author == "rejo-auto" and t.body["auto"]["topic_key"] == f"entity:{ids['a']}"
            assert t.status in ("active", "needs_review") and t.p is not None
        again = await run.tick()
        assert again["built"] == [] and again["stopped"] == "daily cap reached"

        await run.dismiss(tid)
        monkeypatch.setattr(settings(), "auto_thesis_per_day", 5)
        await readiness.refresh()
        async with session() as s:
            c = await s.scalar(select(AutoCandidate).where(AutoCandidate.topic_key == f"entity:{ids['a']}"))
            assert c.state == "dismissed" and c.muted_until > NOW
            assert (await s.get(Thesis, tid)).status == "killed"
    finally:
        llm.set_backend(None)


async def test_budget_stops_auto_builds(monkeypatch):
    await _world()
    llm.set_backend(AutoLLM())

    async def broke(prefix):
        return 999.0

    monkeypatch.setattr(llm, "spent_today", broke)
    try:
        res = await run.tick()
        assert res["built"] == [] and res["stopped"] == "LLM budget"
        async with session() as s:
            assert await s.scalar(select(func.count()).select_from(Thesis)) == 0
    finally:
        llm.set_backend(None)


async def test_backfill_replays_and_scores_provisionally():
    ids = await _world(days_ago=6)
    llm.set_backend(AutoLLM())
    try:
        cutoff = (NOW - timedelta(days=6)).date()
        async with session() as s:
            t = Thesis(question="q", title="Acme HBM", claim="Acme HBM prices rise", stance="long", status="active",
                       p=0.5, p_prior=0.5, as_of=cutoff, author=backfill.AUTHOR)
            s.add(t)
            await s.flush()
            s.add(Pillar(thesis_id=t.id, idx=0, text="Acme Memory HBM contract prices rise", p=0.5, p_prior=0.5,
                         entity_ids=[ids["a"]]))
            # Evidence that arrived after the cutoff.
            src = await s.get(Source, "t:s0")
            it = await s.scalar(select(Item).where(Item.source_id == src.id))
            later = (NOW - timedelta(days=2)).date()
            s.add(Claim(item_id=it.id, source_id=src.id, text="Acme Memory HBM contract prices rose again", quote="q",
                        quote_start=0, entity_ids=[ids["a"]], as_of=later, evidence_class="factual", valid_from=later,
                        score=85, decision="act", status="verified"))
            await s.commit()
            tid = t.id
        r = await backfill.replay(tid)
        assert r["updates"] >= 1, r  # only the post-cutoff claim may move it
        sc = await backfill.score(tid, r["kill_facts"])
        assert sc["dp"] > 0 and sc["evidence_hit"] is True
        pr = await backfill.provisional()
        assert pr["n"] == 1 and pr["evidence_hit_rate"] == 1.0
        async with session() as s:
            assert await s.scalar(select(func.count()).select_from(Resolution)) == 0  # provisional, never a fake Brier
    finally:
        llm.set_backend(None)

"""The evidence harness with a scripted LLM, a fake web search and in-database documents: queue mechanics, the stop
rule, the publish check, shared origins, refusals, the thesis gate and crash recovery."""

import re
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
import respx
from sqlalchemy import select, update

from rejo import llm
from rejo.beliefs import update as beliefs
from rejo.config import settings
from rejo.db import BeliefUpdate, Claim, Entity, Item, Job, Pillar, Source, Thesis, Verification, session
from rejo.harness import documents, gate, jobs, loop, tools, transcripts, verify
from rejo.harness.budget import Budget
from rejo.harness.loop import Atom, Decomposition, Grades, NextAction, PassageGrade
from rejo.harness.verify import AtomVerdict, VerdictOut
from rejo.thesis.models import PillarCheck

NOW = datetime.now(timezone.utc)


class Script:
    """Scripted model: per output type, a callable (user text) -> object, or a list consumed in order."""

    def __init__(self, **h):
        self.h = h
        self.calls: list[str] = []

    async def structured(self, *, model, system, user, output, effort, max_tokens):
        self.calls.append(output.__name__)
        f = self.h[output.__name__]
        if isinstance(f, list):
            f = f.pop(0) if len(f) > 1 else f[0]
        return (f(user) if callable(f) else f), 0.001


def refs(user: str) -> list[str]:
    return re.findall(r'<source id="(P\d+)"', user)


def grade_all(**kw):
    def f(user):
        return Grades(grades=[PassageGrade(passage=r, atom=0, **kw) for r in refs(user)])
    return f


async def setup(text="A Corp raised its purchases from B Inc by 30% this year, the CEO said on the show.",
                quote="A Corp raised its purchases from B Inc by 30% this year", channel="Podcasts", kind="episode",
                claim_text="A Corp raised purchases from B Inc by 30%."):
    async with session() as s:
        a = Entity(kind="company", name="A Corp", ticker="ACRP", domain="acorp.com")
        b = Entity(kind="company", name="B Inc", ticker="BINC", domain="binc.com")
        s.add_all([a, b, Source(id="t:pod", name="Some Podcast", channel=channel, tier="B")])
        await s.flush()
        it = Item(content_hash=f"h{NOW.timestamp()}{claim_text[:8]}", source_id="t:pod", kind=kind, title="Episode 12",
                  body=text, url="https://pod.example/ep12", published_at=NOW)
        s.add(it)
        await s.flush()
        c = Claim(item_id=it.id, source_id="t:pod", text=claim_text, quote=quote, quote_start=0,
                  entities=["A Corp", "B Inc"], entity_ids=[a.id, b.id], as_of=date.today(), evidence_class="factual",
                  valid_from=date.today(), decision="act", score=70, status="single_source", metric_key="purchases")
        s.add(c)
        await s.commit()
        return c.id, a.id, b.id


def fake_web(monkeypatch, pages: dict[str, tuple[str, str]], results: list[list[str]]):
    """pages: url -> (title, text). results: the URL lists successive searches return."""
    calls = {"search": 0, "fetch": []}

    async def web_search(query, *, around=None, domain=None, n=6, client=None):
        i = calls["search"]
        calls["search"] += 1
        urls = results[i] if i < len(results) else []
        return [tools.WebResult(u, pages[u][0]) for u in urls]

    async def fetch(url):
        calls["fetch"].append(url)
        title, text = pages[url]
        return await documents._store(url, access="ok", text=text, title=title, http_status=200, final_url=url,
                                      origin_key=verify.origin.origin_key(url, text))

    monkeypatch.setattr(tools, "web_search", web_search)
    monkeypatch.setattr(documents, "fetch", fetch)
    return calls


DECOMP = Decomposition(atoms=[Atom(text="A Corp raised purchases from B Inc by 30%", type="past_fact", entity="A Corp",
                                   metric="purchases from B Inc", value=30, unit="%")],
                       speaker_role="company_management", first_queries=["B Inc annual report"])


def steps(*acts):
    return [NextAction(why="next", purpose=p, **kw) for p, kw in acts]


# --------------------------------------------------------------------------- queue
async def test_queue_idempotent_skip_locked_retry_dead_and_reap():
    assert await jobs.enqueue("verify_claim", "k1", {"claim_id": 1}) is not None
    assert await jobs.enqueue("verify_claim", "k1", {"claim_id": 1}) is None   # same key: no second job
    await jobs.enqueue("verify_claim", "k2", {"claim_id": 2}, priority=5)
    import asyncio

    a, b = await asyncio.gather(jobs.claim(["verify_claim"], 1), jobs.claim(["verify_claim"], 1))
    assert {j.key for j in a + b} == {"k1", "k2"} and len(a) == len(b) == 1   # never the same job twice
    j = (a + b)[0]
    assert await jobs.fail(j.id, "network") == "queued"
    async with session() as s:
        await s.execute(update(Job).where(Job.id == j.id).values(run_after=NOW - timedelta(minutes=1), attempts=3))
        await s.commit()
    [again] = await jobs.claim(["verify_claim"], 1)
    assert await jobs.fail(again.id, "network") == "dead"                      # out of attempts -> dead letter
    other = [x for x in a + b if x.id != j.id][0]
    async with session() as s:
        await s.execute(update(Job).where(Job.id == other.id).values(locked_at=NOW - timedelta(hours=1)))
        await s.commit()
    assert await jobs.reap() == 1                                              # stale lock from a dead worker
    async with session() as s:
        assert (await s.get(Job, other.id)).status == "queued"


# --------------------------------------------------------------------------- verdict rules
async def test_paper_example_total_revenue_does_not_support_purchases(monkeypatch):
    """Podcast: "A raised purchases from B by 30%". The report says B's total revenue grew 30%: INSUFFICIENT, even when
    the verdict model is fooled, and the open question is kept."""
    cid, _, _ = await setup()
    url = "https://binc.com/ir/annual-report-2026"
    fake_web(monkeypatch, {url: ("B Inc annual report", "B Inc annual report 2026.\n\nB Inc's total revenue grew 30% in "
                                 "the year, driven by demand from many customers including A Corp.")}, [[url], []])
    llm.set_backend(Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "B Inc annual report 2026"}),
                         ("find_source", {"action": "open", "url": url}),
                         ("counter", {"action": "search_web", "query": "A Corp B Inc purchases"}),
                         ("confirm", {"action": "stop"})),
        Grades=grade_all(fit="ambiguous", entity_ok=True, period_ok=True, metric_ok=False, whole_claim=False,
                         relation="supports", quote="B Inc's total revenue grew 30% in the year"),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="SUPPORTED", evidence=["E1"], rationale="30% matches")],
                              rationale="matches", uncertainty="low")))
    try:
        res = await verify.verify_claim(cid)
    finally:
        llm.set_backend(None)
    assert res["verdict"] == "INSUFFICIENT"
    assert res["open_question"]
    async with session() as s:
        v = await s.scalar(select(Verification).where(Verification.claim_id == cid))
        c = await s.get(Claim, cid)
    assert v.verdict == "INSUFFICIENT" and v.policy_version == verify.POLICY_VERSION and len(v.search_trace) >= 3
    assert c.gate == "staged" and c.verdict == "INSUFFICIENT" and c.verification_id == v.id


async def test_transcript_only_is_attributed_only(monkeypatch):
    cid, _, _ = await setup(text="Our CEO said demand for the new chips is very strong into next year.",
                            quote="demand for the new chips is very strong into next year",
                            claim_text="A Corp's CEO says chip demand is very strong into next year.")
    fake_web(monkeypatch, {}, [])
    llm.set_backend(Script(
        Decomposition=Decomposition(atoms=[Atom(text="A Corp CEO says chip demand is very strong", type="attributed")],
                                    speaker_role="company_management"),
        NextAction=steps(("confirm", {"action": "stop"})),
        Grades=Grades(grades=[]),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="SUPPORTED", rationale="the CEO said it")],
                              rationale="said", uncertainty="medium")))
    try:
        res = await verify.verify_claim(cid, budget=Budget(queries=0))
    finally:
        llm.set_backend(None)
    assert res["verdict"] == "ATTRIBUTED_ONLY"   # it was said; the content is not confirmed


async def test_primary_source_supports_and_promotes(monkeypatch):
    cid, _, _ = await setup()
    url = "https://acorp.com/investors/q3-2026"
    text = "A Corp third quarter 2026 results.\n\nA Corp raised its purchases from B Inc by 30% compared with last year."
    fake_web(monkeypatch, {url: ("A Corp Q3 2026", text)}, [[url], []])
    llm.set_backend(Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "A Corp Q3 2026 results"}),
                         ("find_source", {"action": "open", "url": url}),
                         ("counter", {"action": "search_web", "query": "A Corp purchases restated"}),
                         ("confirm", {"action": "stop"})),
        Grades=grade_all(fit="correct", entity_ok=True, period_ok=True, metric_ok=True, whole_claim=True,
                         relation="supports", quote="A Corp raised its purchases from B Inc by 30% compared with last year"),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="SUPPORTED", evidence=["E1"], rationale="stated")],
                              rationale="the company states it", uncertainty="low")))
    try:
        res = await verify.verify_claim(cid)
    finally:
        llm.set_backend(None)
    assert res["verdict"] == "SUPPORTED"
    assert res["gate"]["gate"] == "promoted"


async def test_quote_not_in_document_is_dropped(monkeypatch):
    cid, _, _ = await setup()
    url = "https://acorp.com/investors/q3-2026"
    fake_web(monkeypatch, {url: ("A Corp Q3 2026", "A Corp third quarter 2026 results.\n\nPurchases from B Inc and "
                                 "other vendors were discussed with A Corp's board.")}, [[url], []])
    llm.set_backend(Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "A Corp Q3"}),
                         ("find_source", {"action": "open", "url": url}),
                         ("counter", {"action": "search_web", "query": "A Corp denies"}), ("confirm", {"action": "stop"})),
        Grades=grade_all(fit="correct", entity_ok=True, period_ok=True, metric_ok=True, whole_claim=True,
                         relation="supports", quote="A Corp raised its purchases from B Inc by 30%"),   # invented
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="SUPPORTED", evidence=["E1"], rationale="x")],
                              rationale="x", uncertainty="low")))
    try:
        res = await verify.verify_claim(cid, persist=False)
    finally:
        llm.set_backend(None)
    assert res["verdict"] == "INSUFFICIENT"
    assert any("verbatim" in d["why"] for d in res["dropped"])


SYND = ("Analysts said A Corp raised its purchases from B Inc by 30% this year, according to people familiar with the "
        "matter, as the two companies deepen a supply agreement signed in the spring for components used in servers.")


OTHER = ("In a separate interview, B Inc's sales chief confirmed that A Corp raised its purchases from B Inc by 30% this "
         "year, citing larger orders of networking parts placed through the summer.")


@pytest.mark.parametrize("second, expected", [("UPDATED. " + SYND + " More soon.", "INSUFFICIENT"), (OTHER, "SUPPORTED")])
async def test_syndicated_copies_are_one_origin(monkeypatch, second, expected):
    cid, _, _ = await setup()
    u1, u2 = "https://news-one.example/a-corp-b-inc", "https://news-two.example/story/123"
    fake_web(monkeypatch, {u1: ("Story", SYND), u2: ("Story (reprint)", second)}, [[u1, u2], []])
    llm.set_backend(Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "A Corp B Inc purchases"}),
                         ("confirm", {"action": "open", "url": u1}), ("confirm", {"action": "open", "url": u2}),
                         ("counter", {"action": "search_web", "query": "A Corp denies"}), ("confirm", {"action": "stop"})),
        Grades=grade_all(fit="correct", entity_ok=True, period_ok=True, metric_ok=True, whole_claim=True,
                         relation="supports", quote="A Corp raised its purchases from B Inc by 30% this year"),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="SUPPORTED", evidence=["E1", "E2"], rationale="two")],
                              rationale="two outlets", uncertainty="low")))
    try:
        res = await verify.verify_claim(cid, persist=False)
    finally:
        llm.set_backend(None)
    assert res["dropped"] == []
    assert res["verdict"] == expected        # two copies of one story are not two confirmations; two outlets are


async def test_budget_stop_returns_open_question(monkeypatch):
    cid, _, _ = await setup()
    fake_web(monkeypatch, {}, [])
    llm.set_backend(Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "anything"})),
        Grades=Grades(grades=[]),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="INSUFFICIENT", rationale="nothing")],
                              rationale="nothing found", uncertainty="high", open_question="Is there an A Corp filing?")))
    try:
        res = await verify.verify_claim(cid, budget=Budget(queries=0, pages=0), persist=False)
    finally:
        llm.set_backend(None)
    assert res["verdict"] == "INSUFFICIENT" and res["stopped"].startswith("budget")
    assert res["open_question"]


async def test_resume_from_checkpoint_does_not_redo_steps(monkeypatch):
    cid, _, _ = await setup()
    fake_web(monkeypatch, {}, [[], []])
    script = Script(
        Decomposition=DECOMP,
        NextAction=steps(("find_source", {"action": "search_web", "query": "q1"}),
                         ("counter", {"action": "search_web", "query": "q2"}), ("confirm", {"action": "stop"})),
        Grades=Grades(grades=[]),
        VerdictOut=VerdictOut(atoms=[AtomVerdict(atom=0, verdict="INSUFFICIENT", rationale="-")], rationale="-",
                              uncertainty="high"))
    saved = {}

    class Crash(Exception):
        pass

    async def cp(state):
        saved.update(state)
        if state.get("step") == 1:
            raise Crash

    llm.set_backend(script)
    try:
        with pytest.raises(Crash):
            await verify.verify_claim(cid, checkpoint=cp, persist=False)
        n_decomp = script.calls.count("Decomposition")
        res = await verify.verify_claim(cid, state=dict(saved), persist=False)
    finally:
        llm.set_backend(None)
    assert n_decomp == 1 and script.calls.count("Decomposition") == 1     # resumed, not restarted
    assert res["verdict"] == "INSUFFICIENT" and [t["query"] for t in res["trace"] if t.get("query")] == ["q1", "q2"]


# --------------------------------------------------------------------------- refusals
@respx.mock
async def test_blocked_and_robots_are_recorded_not_retried():
    documents._robots.clear()
    respx.get("https://walled.example/robots.txt").mock(return_value=httpx.Response(404))
    page = respx.get("https://walled.example/report").mock(
        return_value=httpx.Response(403, text="<title>Just a moment...</title> cf-chl-bypass"))
    respx.get("https://private.example/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /"))
    priv = respx.get("https://private.example/doc").mock(return_value=httpx.Response(200, text="secret"))
    d = await documents.fetch("https://walled.example/report")
    assert d.access == "blocked" and page.call_count == 1
    assert (await documents.fetch("https://walled.example/report")).access == "blocked" and page.call_count == 1  # cached refusal
    assert (await documents.fetch("https://private.example/doc")).access == "robots" and priv.call_count == 0


# --------------------------------------------------------------------------- gate
async def test_gate_staged_does_not_move_promoted_does_and_reversal_is_versioned(monkeypatch):
    monkeypatch.setattr(settings(), "verify_gate", True)
    async with session() as s:
        t = Thesis(question="q", title="A Corp", claim="A Corp grows", status="active", p=0.5, p_prior=0.5)
        s.add(t)
        await s.flush()
        s.add(Pillar(thesis_id=t.id, idx=0, text="A Corp buys more from B Inc", p_prior=0.5, p=0.5, metric_key="purchases"))
        await s.commit()
        tid = t.id
    cid, _, _ = await setup()
    llm.set_backend(Script(PillarCheck=PillarCheck(bears_on_it=True, direction="supports", strength="strong",
                                                   explanation="direct")))
    try:
        st = await gate.stage([cid])
        assert st["staged"] == 1 and st["queued"] == 1
        assert (await beliefs.apply([cid]))["updates"] == 0                 # staged: waits for its verdict
        async with session() as s:
            s.add(Verification(claim_id=cid, verdict="SUPPORTED", policy_version="t"))
            s.add(Verification(claim_id=cid, verdict="CONTRADICTED", policy_version="t"))
            await s.commit()
            v1, v2 = (await s.scalars(select(Verification.id).order_by(Verification.id))).all()
        out = await gate.apply_verdict(cid, v1, "SUPPORTED")
        assert out["gate"] == "promoted" and out["beliefs"]["updates"] == 1
        async with session() as s:
            p_up = (await s.scalar(select(Pillar).where(Pillar.thesis_id == tid))).p
        assert p_up > 0.5
        out = await gate.apply_verdict(cid, v2, "CONTRADICTED")
        assert out["gate"] == "blocked" and out["reversed"] == 1
        async with session() as s:
            rows = (await s.scalars(select(BeliefUpdate.source).where(BeliefUpdate.claim_id == cid))).all()
            p_back = (await s.scalar(select(Pillar).where(Pillar.thesis_id == tid))).p
        assert sorted(rows) == ["evidence", "reverify"]                     # history kept, not deleted
        assert abs(p_back - 0.5) < 0.01
    finally:
        llm.set_backend(None)


async def test_primary_claim_passes_the_gate():
    async with session() as s:
        s.add(Source(id="t:sec", name="SEC filings", channel="Filings & IR", tier="A"))
        await s.flush()
        it = Item(content_hash="hsec", source_id="t:sec", kind="filing", title="10-Q", body="Revenue was $5.0 billion.",
                  url="https://www.sec.gov/x", published_at=NOW)
        s.add(it)
        await s.flush()
        c = Claim(item_id=it.id, source_id="t:sec", text="Revenue was $5.0B", quote="Revenue was $5.0 billion.",
                  quote_start=0, as_of=date.today(), evidence_class="factual", valid_from=date.today(), decision="act")
        s.add(c)
        await s.commit()
        cid = c.id
    assert (await gate.stage([cid]))["primary"] == 1
    async with session() as s:
        assert (await s.get(Claim, cid)).gate == "primary"
        assert (await s.scalar(select(Job).limit(1))) is None              # primary records are not re-verified


# --------------------------------------------------------------------------- transcripts
def test_vtt_transcript_segments_with_speakers_and_times():
    vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v Jane Doe>Revenue grew 12% this quarter.\n\n"
           "00:00:04.000 --> 00:00:06.500\n<v Jane Doe>Margins held.\n\n"
           "00:01:02.000 --> 00:01:05.000\n<v Host>And guidance?\n")
    segs = transcripts.parse(vtt, "text/vtt")
    assert [(s.speaker, s.start) for s in segs] == [("Jane Doe", 1.0), ("Host", 62.0)]
    body, index = transcripts.render(segs)
    assert "Jane Doe: Revenue grew 12% this quarter. Margins held." in body
    start, end, spk = transcripts.locate_segment({"segments": index}, body.index("And guidance"))
    assert (start, spk) == (62.0, "Host")
    js = '{"segments": [{"startTime": 3.5, "endTime": 9, "speaker": "CFO", "body": "We expect capex to rise."}]}'
    assert transcripts.parse(js)[0].speaker == "CFO"


def test_decide_forecast_is_at_most_attributed():
    a = Atom(text="A Corp will double revenue in 2027", type="forecast", entity="A Corp")
    ev = [{"relation": "supports", "fit": "correct", "whole": True, "source_kind": "primary", "origin_key": "x"}]
    assert verify.decide(a, "SUPPORTED", ev, said=True)[0] == "ATTRIBUTED_ONLY"
    assert verify.combine(["SUPPORTED", "INSUFFICIENT"]) == "INSUFFICIENT"
    assert verify.combine(["SUPPORTED", "CONTRADICTED"]) == "MIXED"
    assert loop.source_kind("https://www.sec.gov/Archives/x", set()) == "official"


# --------------------------------------------------------------------------- API
async def test_verification_and_labels_api(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from rejo.api.app import app

    cid, _, _ = await setup()
    async with session() as s:
        v = Verification(claim_id=cid, verdict="INSUFFICIENT", policy_version="t", open_question="Where is the filing?",
                         search_trace=[{"step": 1, "action": "search_web", "result": "no results"}])
        s.add(v)
        await s.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = (await c.get(f"/claims/{cid}/verification")).json()
        assert r["latest"]["verdict"] == "INSUFFICIENT" and r["latest"]["open_question"]
        assert (await c.post("/admin/labels/sample")).json()["added"]["supply"] == 1
        todo = (await c.get("/admin/labels")).json()
        assert todo["total"] >= 1 and "verdict" not in {k for k, v in todo["labels"][0].items() if v}   # no hint shown
        lid = todo["labels"][0]["id"]
        assert (await c.put(f"/admin/labels/{lid}", json={"verdict": "SUPPORTED", "passage": "x"})).json()["ok"]
        assert (await c.get("/admin/labels?state=done")).json()["done"] >= 1
        st = (await c.get("/admin/harness")).json()
        assert st["gate_live"] is False and st["budget_usd"] == settings().verify_daily_budget_usd


def test_eval_metrics_and_report():
    from rejo.evals import verify as ev

    rows = [{"label_id": i, "claim_id": i, "category": c, "label": lab, "pred": pred, "usd": 0.1, "seconds": 2.0,
             "covers": cov, "dropped": 0, "error": None, "moves_thesis": None}
            for i, (c, lab, pred, cov) in enumerate([("financial", "SUPPORTED", "SUPPORTED", True),
                                                     ("supply", "INSUFFICIENT", "SUPPORTED", False),
                                                     ("forecast", "ATTRIBUTED_ONLY", "ATTRIBUTED_ONLY", False),
                                                     ("wrong_number", "CONTRADICTED", "INSUFFICIENT", False)])]
    m = ev.metrics(rows)
    assert m["false_support_rate"][0] == 0.5 and m["contradiction_catch"][0] == 0.0 and m["passage_coverage"][0] == 1.0
    assert "false_support_rate" in ev.report([{"arm": "C", "n": 4, "metrics": m, "rows": rows}])
    assert ev.wilson(0, 0) is None

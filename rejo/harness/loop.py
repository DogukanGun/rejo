"""The research loop (ReAct): the model sees the claim, the evidence so far, what is still missing, the lessons from
earlier runs and what budget is left, and picks ONE next action. The harness runs it, grades what came back
(CRAG-style: right company, period, metric, whole claim?), records it in the trace and checkpoints the state.
A job killed mid-loop resumes from its last checkpoint."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Awaitable, Callable, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.db import HarnessMemory, session
from rejo.harness import documents, tools
from rejo.harness.budget import LEDGER, Budget, OutOfBudget
from rejo.harness.origin import canonical_url, domain, near_copy

log = logging.getLogger("rejo.harness")
SOCIAL = ("x.com", "twitter.com", "reddit.com", "youtube.com", "youtu.be", "linkedin.com", "instagram.com",
          "facebook.com", "tiktok.com", "stocktwits.com")
OFFICIAL = ("sec.gov", "europa.eu", "gov", "bls.gov", "census.gov", "federalreserve.gov", "ecb.europa.eu", "oecd.org",
            "imf.org", "worldbank.org", "esma.europa.eu", "bafin.de", "fca.org.uk", "eia.gov", "fda.gov")
RISKS = Literal["number", "currency", "pct_vs_pp", "name", "negation", "visual_reference"]


# --------------------------------------------------------------------------- model I/O schemas
class Atom(BaseModel):
    text: str
    type: Literal["past_fact", "attributed", "forecast", "opinion", "causal"]
    entity: str | None = None
    product: str | None = None
    period: str | None = None
    metric: str | None = None
    value: float | None = None
    unit: str | None = None
    currency: str | None = None
    consolidation: str | None = None
    risks: list[RISKS] = []


class Decomposition(BaseModel):
    atoms: list[Atom]
    speaker_role: Literal["company_management", "company_document", "analyst", "journalist", "investor", "expert",
                          "official", "anonymous", "unknown"]
    cites: str | None = None
    first_queries: list[str] = []


class PassageGrade(BaseModel):
    passage: str            # P1, P2, ...
    atom: int               # 0-based atom index
    fit: Literal["correct", "ambiguous", "incorrect"]
    entity_ok: bool
    period_ok: bool
    metric_ok: bool
    whole_claim: bool
    relation: Literal["supports", "contradicts", "context", "unrelated"]
    quote: str
    note: str = ""


class Grades(BaseModel):
    grades: list[PassageGrade]


class NextAction(BaseModel):
    action: Literal["search_web", "open", "search_corpus", "stop"]
    purpose: Literal["find_source", "confirm", "counter", "refine"]
    query: str | None = None
    domain: str | None = None
    url: str | None = None
    why: str


GRADE_SYSTEM = """You check, strictly, whether passages bear on atomic claims. Return one grade per (passage, atom) \
pair that is related; skip pairs that are unrelated.
fit: correct = same company, same period, same metric and scope; ambiguous = related but the scope is unclear \
(period, unit, segment, or only part of the claim); incorrect = a different company, period or metric.
relation: supports = the passage states the claim in the claim's scope; contradicts = it states something incompatible \
in the same scope; context = relevant but neither; unrelated.
whole_claim: true only if the passage covers the whole atom, not part of it ("is a supplier" does not cover "30% of \
revenue"; growth of B's total revenue does not cover growth of A's purchases from B).
Keep these apart: guidance vs actuals, percent vs percentage points, company total vs segment, currencies, fiscal vs \
calendar periods, negations.
quote: copy the decisive sentence(s) from the passage exactly, character for character."""

NEXT_SYSTEM = """You run the research that verifies one claim against original sources. Choose ONE action per turn.
- search_web: a focused query (company, document type, period). Set `domain` to search one site, e.g. the company's \
investor-relations domain.
- open: read a page listed under results (the url must be one of them). Read the document itself; a search snippet is \
never evidence.
- search_corpus: search rejo's existing evidence (filings, transcripts, earlier claims).
- stop: when every atom has a passage that settles it, or nothing more can be found within the budget.
Order of sources: first the document the claim relies on (the company's own release, filing or call transcript, the \
report a news story cites), then official sources in the claim's date window, then reputable secondary reporting. \
Also look for contradicting evidence (purpose=counter): corrections, restatements, denials, the other party's figures, \
and the view of customers, suppliers or competitors. Avoid the queries and domains listed under lessons. Never repeat \
a query. A page that refused access stays refused: choose another source."""


# --------------------------------------------------------------------------- the case being verified
@dataclass
class Case:
    claim_id: int
    text: str
    quote: str
    as_of: date
    item_id: int
    item_url: str
    item_kind: str
    item_text: str
    item_links: list[str]
    source: str
    channel: str
    self_kind: str                       # source kind of the claim's own item
    entity_ids: list[int]
    names: list[str]
    own_domains: set[str]
    arm: str = "C"
    atoms: list[Atom] = field(default_factory=list)


def source_kind(url: str, own_domains: set[str]) -> str:
    d = domain(url) if url else ""
    if not d:
        return "secondary"
    if d in own_domains:
        return "primary"
    if any(d == o or d.endswith("." + o) for o in OFFICIAL):
        return "official"
    if d in SOCIAL:
        return "social"
    return "secondary"


def atoms_block(atoms: list[Atom]) -> str:
    out = []
    for i, a in enumerate(atoms):
        scope = ", ".join(f"{k}={v}" for k, v in a.model_dump().items()
                          if k not in ("text", "type", "risks") and v not in (None, ""))
        out.append(f"A{i} [{a.type}] {a.text}" + (f"  ({scope})" if scope else "")
                   + (f"  risks: {', '.join(a.risks)}" if a.risks else ""))
    return "\n".join(out)


def evidence_table(evidence: list[dict]) -> str:
    if not evidence:
        return "(none yet)"
    return "\n".join(
        f"{e['ref']} A{e['atom']} {e['relation']}/{e['fit']}{'' if e.get('whole') else ' partial'} · {e['source_kind']} · "
        f"{e.get('title') or e.get('url') or ''}"[:220] + f"\n   \"{(e.get('quote') or '')[:240]}\"" for e in evidence)


# --------------------------------------------------------------------------- lessons (Reflexion-style memory)
async def lessons(case: Case) -> list[str]:
    scopes = [f"entity:{e}" for e in case.entity_ids[:4]]
    async with session() as s:
        rows = (await s.execute(select(HarnessMemory.scope, HarnessMemory.kind, HarnessMemory.note)
                                .where((HarnessMemory.scope.in_(scopes)) | (HarnessMemory.kind == "blocked_domain"))
                                .order_by(HarnessMemory.hits.desc()).limit(14))).all()
    return [f"{k} ({sc}): {n}" for sc, k, n in rows]


async def remember(scope: str, kind: str, note: str) -> None:
    try:
        async with session() as s:
            await s.execute(insert(HarnessMemory).values(scope=scope, kind=kind, note=note[:300]).on_conflict_do_update(
                constraint="uq_harness_memory", set_={"hits": HarnessMemory.hits + 1}))
            await s.commit()
    except Exception as exc:
        log.info("memory write: %s", exc)


# --------------------------------------------------------------------------- grading
async def grade(case: Case, passages: list[dict], budget: Budget) -> list[PassageGrade]:
    """passages: [{ref, text, title, url, published}] -> grades. One cheap call per batch."""
    if not passages or not case.atoms:
        return []
    budget.check()
    user = (f"Atomic claims:\n{atoms_block(case.atoms)}\n\nPassages:\n" + "\n".join(
        llm.source_block(p["text"], id=p["ref"], title=p.get("title") or "", url=p.get("url") or "",
                         published=p.get("published") or "") for p in passages))
    m = llm.meter.get() or {}
    before = m.get("usd", 0.0)
    out = await llm.structured(Grades, system=GRADE_SYSTEM, user=user, tier="bulk", effort="low", max_tokens=3000,
                               ledger=LEDGER)
    budget.charge((llm.meter.get() or {}).get("usd", 0.0) - before)
    refs = {p["ref"] for p in passages}
    return [g for g in out.grades if g.passage in refs and 0 <= g.atom < len(case.atoms)]


def _next_ref(state: dict) -> int:
    state["n_passages"] = state.get("n_passages", 0) + 1
    return state["n_passages"]


async def grade_document(case: Case, state: dict, budget: Budget, doc, *, purpose: str) -> str:
    """Read a fetched document: pick passages in code, grade them, keep the ones in scope as evidence."""
    claim_txt = " ".join(a.text for a in case.atoms) or case.text
    found = tools.find_passages(doc.text or "", claim=claim_txt, quote=case.quote, names=case.names)
    if not found:
        return "no passage mentions the company, the numbers or the claim"
    copy = bool(case.item_text and doc.text and near_copy(doc.text, case.item_text))
    ps = []
    for p in found:
        ps.append({"ref": f"P{_next_ref(state)}", "text": p.text, "title": doc.title, "url": doc.final_url or doc.canonical_url,
                   "published": doc.published_at.date().isoformat() if doc.published_at else "", "offset": p.offset,
                   "page": p.page})
    grades = await grade(case, ps, budget)
    by_ref = {p["ref"]: p for p in ps}
    kept = 0
    url = doc.final_url or doc.canonical_url
    for g in grades:
        p = by_ref[g.passage]
        if g.fit == "incorrect" or g.relation == "unrelated":
            if not g.entity_ok:
                for e in case.entity_ids[:1]:
                    await remember(f"entity:{e}", "bad_match", f"{doc.title or domain(url)} is about another company")
            elif not g.period_ok and case.atoms[g.atom].period:
                for e in case.entity_ids[:1]:
                    await remember(f"entity:{e}", "needs_date_filter",
                                   f"pages often cover another period; put the period ({case.atoms[g.atom].period}) in the query")
            continue
        kept += 1
        state["evidence"].append({
            "ref": f"E{len(state['evidence']) + 1}", "kind": "doc", "atom": g.atom, "relation": g.relation, "fit": g.fit,
            "whole": g.whole_claim, "entity_ok": g.entity_ok, "period_ok": g.period_ok, "metric_ok": g.metric_ok,
            "quote": g.quote, "passage": p["text"], "note": g.note, "url": url, "title": doc.title,
            "document_id": doc.id, "locator": {"offset": p["offset"], **({"page": p["page"]} if p["page"] else {})},
            "source_kind": "copy" if copy else source_kind(url, case.own_domains), "origin_key": doc.origin_key,
            "published_at": doc.published_at.isoformat() if doc.published_at else None, "purpose": purpose})
    return f"{len(found)} passages read, {kept} in scope" + (" (a copy of the claim's own source)" if copy else "")


async def grade_corpus(case: Case, state: dict, budget: Budget, hits: list[tools.CorpusHit], *, purpose: str) -> str:
    seen = {e.get("evidence_claim_id") for e in state["evidence"]}
    hits = [h for h in hits if h.claim_id not in seen][:8]
    if not hits:
        return "nothing new in the corpus"
    ps = [{"ref": f"P{_next_ref(state)}", "text": f"{h.text}\nquote: {h.quote}", "title": f"{h.source} ({h.channel})",
           "url": h.url, "published": h.as_of.isoformat(), "hit": h} for h in hits]
    grades = await grade(case, ps, budget)
    by_ref = {p["ref"]: p for p in ps}
    kept = 0
    for g in grades:
        if g.fit == "incorrect" or g.relation == "unrelated":
            continue
        h: tools.CorpusHit = by_ref[g.passage]["hit"]
        kept += 1
        kind = "primary" if h.primary else ("social" if h.channel in ("X", "Reddit") else
                                            "transcript" if h.item_kind in ("episode", "video", "transcript") else "secondary")
        state["evidence"].append({
            "ref": f"E{len(state['evidence']) + 1}", "kind": "corpus", "atom": g.atom, "relation": g.relation,
            "fit": g.fit, "whole": g.whole_claim, "entity_ok": g.entity_ok, "period_ok": g.period_ok,
            "metric_ok": g.metric_ok, "quote": g.quote, "passage": f"{h.text}\nquote: {h.quote}", "note": g.note,
            "url": h.url, "title": f"{h.source} · {h.as_of}", "evidence_claim_id": h.claim_id, "locator": {},
            "source_kind": kind, "origin_key": f"src:{h.source}", "published_at": h.as_of.isoformat(), "purpose": purpose})
    return f"{len(hits)} corpus claims graded, {kept} in scope"


# --------------------------------------------------------------------------- the loop
Checkpoint = Callable[[dict], Awaitable[None]]


def gaps(case: Case, state: dict) -> list[str]:
    out = []
    for i in range(len(case.atoms)):
        ev = [e for e in state["evidence"] if e["atom"] == i and e["fit"] == "correct" and e["relation"] != "context"]
        if not ev:
            out.append(f"A{i}: no in-scope passage yet")
        elif not any(e["source_kind"] in ("primary", "official") for e in ev):
            out.append(f"A{i}: only secondary evidence so far")
    if not state.get("counter_done"):
        out.append("no counter-evidence search yet")
    return out


async def _act(case: Case, state: dict, budget: Budget, a: NextAction) -> str:
    if a.action == "search_web":
        q = (a.query or "").strip()
        if not q or q.lower() in {x.lower() for x in state["queries"]}:
            return "empty or repeated query: choose another"
        unread = [k for k in state["results"] if k not in state["opened"]]
        last = next((t["action"] for t in reversed(state["trace"]) if t["action"] != "search_corpus"), None)
        if unread and last == "search_web" and a.purpose != "counter":
            return "results are listed but none was read: open the most promising one before searching again"
        budget.take_query()
        state["queries"].append(q)
        if a.purpose == "counter":
            state["counter_done"] = True
        before = (llm.meter.get() or {}).get("usd", 0.0)
        res = await tools.web_search(q, around=case.as_of, domain=(a.domain or None))
        budget.charge((llm.meter.get() or {}).get("usd", 0.0) - before)
        if not res:
            for e in case.entity_ids[:1]:
                await remember(f"entity:{e}", "dead_query", q)
            return "no results"
        for r in res:
            state["results"].setdefault(canonical_url(r.url), {"url": r.url, "title": r.title, "snippet": r.snippet,
                                                               "published": r.published})
        return f"{len(res)} results"
    if a.action == "open":
        url = (a.url or "").strip()
        canon = canonical_url(url) if url else ""
        known = set(state["results"]) | {canonical_url(u) for u in case.item_links}
        if canon not in known:
            return "that url is not among the results: open a listed one"
        if canon in state["opened"]:
            return "already opened"
        budget.take_page()
        state["opened"].append(canon)
        doc = await documents.fetch(url)
        if doc.access != "ok":
            await remember(f"domain:{domain(url)}", "blocked_domain", f"{domain(url)} refuses automated reading ({doc.access})")
            return f"refused ({doc.access}); not retried"
        return await grade_document(case, state, budget, doc, purpose=a.purpose)
    if a.action == "search_corpus":
        if state.get("corpus_searches", 0) >= 2:
            return "corpus already searched twice"
        state["corpus_searches"] = state.get("corpus_searches", 0) + 1
        hits = await tools.search_corpus([a.query or case.text], case.entity_ids, exclude_item=case.item_id)
        return await grade_corpus(case, state, budget, hits, purpose=a.purpose)
    return "stop"


def _prompt(case: Case, state: dict, budget: Budget, lessons_: list[str]) -> str:
    results = [f"R{i + 1} {'[opened] ' if k in state['opened'] else ''}{r['url']} · {r.get('title') or ''}"
               f"{' · ' + r['snippet'] if r.get('snippet') else ''}{' · ' + r['published'] if r.get('published') else ''}"
               for i, (k, r) in enumerate(state["results"].items())]
    trace = [f"{t['step']}. {t['action']} {t.get('query') or t.get('url') or ''} -> {t['result']}" for t in state["trace"][-8:]]
    return (f"Claim (from {case.source}, {case.channel}, {case.as_of}): {case.text}\nQuote: \"{case.quote[:400]}\"\n"
            f"Company domains: {', '.join(sorted(case.own_domains)) or 'unknown'}\n\nAtoms:\n{atoms_block(case.atoms)}\n\n"
            f"Evidence so far:\n{evidence_table(state['evidence'])}\n\nStill missing:\n- " + "\n- ".join(gaps(case, state) or ["nothing"])
            + f"\n\nResults:\n{chr(10).join(results) or '(none)'}\n\nSteps so far:\n{chr(10).join(trace) or '(none)'}\n\n"
            f"Lessons from earlier runs:\n{chr(10).join(lessons_) or '(none)'}\n\nBudget: {budget.left()}")


async def research(case: Case, state: dict, budget: Budget, checkpoint: Checkpoint | None = None,
                   max_steps: int = 16) -> None:
    """Run until the model stops, the evidence is complete or a limit is hit. Raises nothing for limits: the reason
    lands in state['stopped']."""
    lessons_ = await lessons(case)
    while state["step"] < max_steps:
        if not gaps(case, state):
            state["stopped"] = "evidence complete"
            return
        try:
            budget.check()
            before = (llm.meter.get() or {}).get("usd", 0.0)
            a = await llm.structured(NextAction, system=NEXT_SYSTEM, user=_prompt(case, state, budget, lessons_),
                                     tier="bulk", effort="low", max_tokens=600, ledger=LEDGER, use_cache=False)
            budget.charge((llm.meter.get() or {}).get("usd", 0.0) - before)
            if a.action == "stop":
                if not state.get("counter_done") and budget.used_queries < budget.queries and not state.get("nudged"):
                    state["nudged"] = True
                    result = "before stopping, run one counter-evidence search (purpose=counter)"
                else:
                    state["trace"].append({"step": state["step"] + 1, "action": "stop", "why": a.why[:300], "result": "stop"})
                    state["stopped"] = f"model stopped: {a.why[:200]}"
                    return
            else:
                try:
                    result = await _act(case, state, budget, a)
                except llm.BudgetExceeded:
                    raise
                except llm.LLMError as exc:  # one failed search or grade is a step, not the end of the job
                    result = f"error: {str(exc)[:200]}"
        except OutOfBudget as exc:
            state["stopped"] = f"budget: {exc.what}"
            return
        except llm.BudgetExceeded:
            raise
        except llm.LLMError as exc:
            state["stopped"] = f"planner error: {str(exc)[:200]}"
            return
        state["step"] += 1
        state["trace"].append({"step": state["step"], "action": a.action, "purpose": a.purpose, "query": a.query,
                               "domain": a.domain, "url": a.url, "why": a.why[:300], "result": result[:300]})
        if checkpoint:
            await checkpoint(state)
    state["stopped"] = "step limit"


async def fixed_search(case: Case, state: dict, budget: Budget, pages: int = 3) -> None:
    """Arm B: one search on the claim as written, open the top pages, grade them. No planning, no counter search."""
    try:
        budget.take_query()
        before = (llm.meter.get() or {}).get("usd", 0.0)
        res = await tools.web_search(case.text[:300], around=case.as_of)
        budget.charge((llm.meter.get() or {}).get("usd", 0.0) - before)
        state["queries"].append(case.text[:300])
        for r in res[:pages]:
            budget.take_page()
            doc = await documents.fetch(r.url)
            result = await grade_document(case, state, budget, doc, purpose="confirm") if doc.access == "ok" else f"refused ({doc.access})"
            state["step"] += 1
            state["trace"].append({"step": state["step"], "action": "open", "url": r.url, "result": result})
    except OutOfBudget as exc:
        state["stopped"] = f"budget: {exc.what}"

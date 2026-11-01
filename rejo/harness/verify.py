"""verify_claim: the six steps of the research note, as one provider-independent function.

  1. decompose   split into atomic claims with type and scope (SAFE-style); flag transcription risks
  2. reuse       a fresh verification with the same scope answers it; copies of old stories add nothing
  3. research    the document the claim relies on first, then official sources, then secondary (ReAct loop)
  4. grade       every passage: right company, period, metric, the whole claim? (CRAG-style); counter-search too
  5. verdict     SUPPORTED | CONTRADICTED | MIXED | INSUFFICIENT | ATTRIBUTED_ONLY; conflicts go to the audit model
  6. publish     code, not a model: quotes must be found verbatim, numbers must match, entity and period must fit;
                 anything that fails is dropped and the verdict re-derived from what survives

Arms for the eval: A = the existing truth status, B = fixed search + grading, C = everything above.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select, update

from rejo import llm
from rejo.config import settings
from rejo.db import Claim, Document, Entity, EntityAlias, EvidenceLink, Item, Source, Verification, session
from rejo.evidence.extract import locate
from rejo.harness import loop, origin
from rejo.harness.budget import LEDGER, Budget, OutOfBudget
from rejo.harness.loop import Atom, Case, Decomposition
from rejo.harness.origin import domain
from rejo.truth.numeric import verify as numeric_verify

log = logging.getLogger("rejo.harness")
POLICY_VERSION = "verify-2026-10-24.1"
VERDICT = Literal["SUPPORTED", "CONTRADICTED", "MIXED", "INSUFFICIENT", "ATTRIBUTED_ONLY"]
MAX_ATOMS = 4
REVIEW_DAYS = {"SUPPORTED": 90, "CONTRADICTED": 60, "MIXED": 30, "INSUFFICIENT": 14, "ATTRIBUTED_ONLY": 45}
SAID_TYPES = ("attributed", "forecast", "opinion")

DECOMPOSE_SYSTEM = """You prepare one claim from an investment-research source for fact-checking.
Split it into atomic claims: "A is growing and depends on B" is two. At most 4, only the ones an investor would act on.
type: past_fact (happened / is the case), attributed (a statement someone made whose content matters), forecast \
(about the future, including guidance), opinion (a judgement), causal (X caused or drives Y).
Scope per atom: the company (entity), product, period (fiscal period or date: FY2025Q3, 2025-09, 2027), metric, value, \
unit, currency, consolidation (company total, segment, region).
risks (spoken or translated sources): numbers, currency, pct_vs_pp (percent vs percentage points), name, negation, \
visual_reference (the speaker points at a slide or chart the text does not contain).
cites: the document, report or dataset the claim says it relies on, if any.
first_queries: 1 to 3 web searches that would find the original document behind the claim (company + document type + \
period), not news about it."""

VERDICT_SYSTEM = """You decide one verdict per atomic claim, from the numbered evidence only.
SUPPORTED: evidence in the claim's scope states it. CONTRADICTED: reliable evidence in the same scope states otherwise. \
MIXED: both exist (explain the split). INSUFFICIENT: not enough to decide. ATTRIBUTED_ONLY: it is established that the \
statement was made, but its content is not independently confirmed.
Rules. Not finding a refutation is not support. A transcript, a post or an interview proves only that something was \
said. A company's statement about the future proves the statement, not the outcome: a forecast is at most \
ATTRIBUTED_ONLY, and resolves_at is the date it can be checked (YYYY-MM-DD). Copies of one wire story are one source. \
A different quarter, currency, unit or consolidation scope is not the same claim. Cite evidence by its E-number and only \
evidence in the claim's scope. When evidence is missing, state exactly what is missing as open_question."""


class AtomVerdict(BaseModel):
    atom: int
    verdict: VERDICT
    evidence: list[str] = []
    rationale: str


class VerdictOut(BaseModel):
    atoms: list[AtomVerdict]
    rationale: str
    uncertainty: Literal["low", "medium", "high"]
    open_question: str | None = None
    resolves_at: str | None = None


# --------------------------------------------------------------------------- loading
async def load_case(claim_id: int, arm: str = "C") -> Case | None:
    from rejo.harness.gate import is_primary

    async with session() as s:
        row = (await s.execute(select(Claim, Source, Item).join(Source, Source.id == Claim.source_id)
                               .join(Item, Item.id == Claim.item_id).where(Claim.id == claim_id))).first()
        if row is None:
            return None
        c, src, it = row
        ents = (await s.scalars(select(Entity).where(Entity.id.in_(c.entity_ids or [])))).all()
        aliases = (await s.scalars(select(EntityAlias.alias).where(EntityAlias.entity_id.in_(c.entity_ids or []))
                                   .limit(40))).all() if c.entity_ids else []
    own = {domain(f"https://{e.domain}") for e in ents if e.domain}
    names = sorted({*(c.entities or []), *(e.name for e in ents), *(e.ticker for e in ents if e.ticker),
                    *(a for a in aliases if len(a) > 3)}, key=len, reverse=True)[:20]
    kind = ("primary" if is_primary(src, it, own) else "social" if src.channel in ("X", "Reddit")
            else "transcript" if it.kind in ("episode", "video", "transcript") else "secondary")
    return Case(claim_id=c.id, text=c.text, quote=c.quote, as_of=c.as_of, item_id=it.id, item_url=it.url or "",
                item_kind=it.kind, item_text=f"{it.title}\n\n{it.body}", item_links=list((it.meta or {}).get("links") or [])[:30],
                source=src.name, channel=src.channel, self_kind=kind, entity_ids=list(c.entity_ids or []), names=names,
                own_domains=own, arm=arm)


def _self_evidence(case: Case) -> dict:
    """The claim's own source proves what was said (and by whom), nothing more."""
    return {"ref": "E0", "kind": "self", "atom": -1, "relation": "said", "fit": "correct", "whole": True,
            "quote": case.quote, "passage": case.quote, "url": case.item_url, "title": f"{case.source} (the claim's own source)",
            "source_kind": case.self_kind, "origin_key": f"self:{case.item_id}", "locator": {}, "entity_ok": True,
            "period_ok": True, "metric_ok": True}


def scope_key(a: Atom, entity_ids: list[int]) -> str | None:
    """Normalised scope for reuse. Only numeric facts with a period are safe to reuse across claims."""
    if a.type not in ("past_fact", "attributed") or a.value is None or not a.period or not entity_ids:
        return None
    norm = lambda x: re.sub(r"[^a-z0-9]+", "", (x or "").lower())
    return "|".join([str(min(entity_ids)), norm(a.metric), norm(a.period), norm(a.unit), norm(a.currency),
                     norm(a.consolidation) or "total"])


# --------------------------------------------------------------------------- step 2: reuse
async def reuse(case: Case) -> Verification | None:
    if len(case.atoms) != 1 or not (key := scope_key(case.atoms[0], case.entity_ids)):
        return None
    since = datetime.now(timezone.utc) - timedelta(days=settings().verify_fresh_days)
    async with session() as s:
        v = await s.scalar(select(Verification).where(
            Verification.scope_key == key, Verification.superseded_by.is_(None), Verification.created_at >= since,
            Verification.verdict.in_(["SUPPORTED", "CONTRADICTED"]), Verification.claim_id != case.claim_id,
            Verification.policy_version == POLICY_VERSION).order_by(Verification.id.desc()).limit(1))
        if v is None:
            return None
        prev = (v.atoms or [{}])[0].get("value")
        cur = case.atoms[0].value
        if prev is None or cur is None or abs(prev - cur) > 0.05 * max(abs(prev), abs(cur), 1e-9):
            return None  # same scope, different number: research it, the old verdict does not transfer
        s.expunge(v)
        return v


# --------------------------------------------------------------------------- step 6: the publish check
async def _texts(evidence: list[dict]) -> dict[int, str]:
    ids = [e["document_id"] for e in evidence if e.get("document_id")]
    if not ids:
        return {}
    async with session() as s:
        return dict((await s.execute(select(Document.id, Document.text).where(Document.id.in_(ids)))).all())


def _year_ok(period: str | None, e: dict) -> bool:
    years = re.findall(r"(?:19|20)\d{2}", period or "")
    if not years:
        short = re.findall(r"(?:FY|Q[1-4])\s*'?(\d{2})\b", period or "", re.I)
        years = [f"20{y}" for y in short]
    if not years:
        return True
    hay = " ".join([e.get("passage") or "", e.get("title") or "", e.get("quote") or ""])
    if any(y in hay or f"FY{y[2:]}" in hay or f"'{y[2:]}" in hay for y in years):
        return True
    pub = (e.get("published_at") or "")[:4]
    return bool(pub) and any(abs(int(pub) - int(y)) <= 1 for y in years)


def check_evidence(e: dict, a: Atom, names: list[str], doc_text: str | None) -> str | None:
    """None if the evidence survives; else why it was dropped."""
    q = (e.get("quote") or "").strip()
    if len(q) < 12:
        return "no usable quote"
    source = doc_text if e["kind"] == "doc" else e.get("passage") or ""
    if not source or locate(q, source) is None:
        return "quote not found verbatim in the source"
    if not e.get("entity_ok"):
        return "different company"
    hay = f"{e.get('passage') or ''} {e.get('title') or ''}".lower()
    if names and not any(n.lower() in hay for n in names):
        return "company not named in the passage"
    if not e.get("period_ok") or not _year_ok(a.period, e):
        return "different period"
    if e["relation"] == "supports" and a.value is not None:
        v = numeric_verify(a.value, a.unit, q, e.get("passage") or "")
        if v.status not in ("ok", "rescaled", "derived"):
            return f"number not in the quote ({v.note})"
    return None


def decide(a: Atom, model_v: str, ev: list[dict], said: bool) -> tuple[str, list[dict]]:
    """Code's verdict for one atom from the evidence that survived the publish check."""
    sup = [e for e in ev if e["relation"] == "supports" and e["fit"] == "correct" and e.get("whole")
           and e["source_kind"] not in ("social", "transcript", "copy")]
    con = [e for e in ev if e["relation"] == "contradicts" and e["fit"] == "correct" and e["source_kind"] not in ("social", "copy")]
    strong = [e for e in sup if e["source_kind"] in ("primary", "official")]
    independent = len({e.get("origin_key") or e.get("url") for e in sup})
    supported = bool(strong) or independent >= 2       # one secondary story is not confirmation; ten copies are one
    fallback = "ATTRIBUTED_ONLY" if (a.type in SAID_TYPES and said) else "INSUFFICIENT"
    if a.type in ("forecast", "opinion"):
        if model_v == "CONTRADICTED" and con:
            return "CONTRADICTED", con
        return ("ATTRIBUTED_ONLY", sup) if (said or sup) else ("INSUFFICIENT", [])
    if model_v in ("SUPPORTED", "MIXED") and supported and con:
        return "MIXED", sup + con
    if model_v == "SUPPORTED" and supported:
        return "SUPPORTED", sup
    if model_v in ("CONTRADICTED", "MIXED") and con:
        return ("MIXED", sup + con) if supported else ("CONTRADICTED", con)
    return fallback, []


def combine(verdicts: list[str]) -> str:
    vs = set(verdicts)
    if not vs:
        return "INSUFFICIENT"
    if "MIXED" in vs or ("SUPPORTED" in vs and "CONTRADICTED" in vs):
        return "MIXED"
    if "CONTRADICTED" in vs:
        return "CONTRADICTED"
    if vs == {"SUPPORTED"}:
        return "SUPPORTED"
    if vs <= {"SUPPORTED", "ATTRIBUTED_ONLY"}:
        return "ATTRIBUTED_ONLY"
    return "INSUFFICIENT"


# --------------------------------------------------------------------------- verdict
def _verdict_user(case: Case, state: dict) -> str:
    ev = [e for e in state["evidence"] if e["kind"] == "self" or (e["fit"] != "incorrect" and e["relation"] != "unrelated")]
    lines = [f"{e['ref']} [{e['source_kind']}] {'A' + str(e['atom']) if e['atom'] >= 0 else 'claim'} "
             f"{e['relation']}/{e['fit']}{'' if e.get('whole') else ' (partial)'} · {e.get('title') or e.get('url') or ''}"
             f"{' · ' + e['published_at'][:10] if e.get('published_at') else ''}\n"
             + llm.source_block(e.get("quote") or "", note=e.get("note") or "") for e in ev]
    return (f"Claim (from {case.source}, {case.channel}, {case.as_of}): {case.text}\n\nAtoms:\n{loop.atoms_block(case.atoms)}\n\n"
            f"Evidence:\n" + "\n".join(lines) + f"\n\nResearch stopped: {state.get('stopped') or '-'}")


async def _ask_verdict(case: Case, state: dict, tier: str) -> VerdictOut:
    return await llm.structured(VerdictOut, system=VERDICT_SYSTEM, user=_verdict_user(case, state), tier=tier,
                                effort="medium", max_tokens=3000, ledger=LEDGER)


def _date(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10]) if s else None
    except ValueError:
        return None


# --------------------------------------------------------------------------- the whole thing
def new_state() -> dict:
    return {"phase": "start", "atoms": [], "evidence": [], "trace": [], "results": {}, "opened": [], "queries": [],
            "step": 0, "counter_done": False, "stopped": None}


async def verify_claim(claim_id: int, *, arm: str = "C", job_id: int | None = None, state: dict | None = None,
                       checkpoint: loop.Checkpoint | None = None, persist: bool = True, allow_reuse: bool = True,
                       budget: Budget | None = None) -> dict:
    """Verify one claim. Returns {verdict, verification_id, ...}. persist=False runs it dry (the eval)."""
    t0 = time.monotonic()
    case = await load_case(claim_id, arm)
    if case is None:
        return {"error": "claim not found"}
    budget = budget or Budget.default()
    state = state or new_state()
    meter = {"usd": 0.0, "tokens_in": 0, "tokens_out": 0, "calls": 0, **state.get("meter", {})}
    tok_m, tok_j = llm.meter.set(meter), llm.job_ctx.set((job_id, POLICY_VERSION))
    try:
        if arm == "A":
            return await _arm_a(case)
        # 1. decompose
        if state["phase"] == "start":
            if arm == "C":
                d = await llm.structured(Decomposition, system=DECOMPOSE_SYSTEM, ledger=LEDGER, tier="bulk", effort="low",
                                         max_tokens=1500, user=f"Source: {case.source} ({case.channel}), {case.as_of}\n"
                                         + llm.source_block(f"{case.text}\nquote: {case.quote}", kind=case.item_kind))
                atoms = d.atoms[:MAX_ATOMS] or [Atom(text=case.text, type="past_fact")]
                state["role"], state["cites"], state["first_queries"] = d.speaker_role, d.cites, d.first_queries[:3]
            else:
                atoms = [Atom(text=case.text, type="past_fact")]
            state["atoms"] = [a.model_dump() for a in atoms]
            state["evidence"] = [_self_evidence(case)]
            state["phase"] = "reuse"
        case.atoms = [Atom.model_validate(a) for a in state["atoms"]]
        # 2. reuse
        if state["phase"] == "reuse":
            state["phase"] = "corpus"
            if arm == "C" and allow_reuse and (old := await reuse(case)):
                return await _persist_reuse(case, old, job_id, persist, t0, meter)
        # 3/4. research + grading: our own corpus first, then the web
        if state["phase"] == "corpus":
            try:
                hits = await loop.tools.search_corpus([a.text for a in case.atoms] + state.get("first_queries", []),
                                                      case.entity_ids, exclude_item=case.item_id)
                note = await loop.grade_corpus(case, state, budget, hits, purpose="find_source")
            except OutOfBudget as exc:
                note = f"budget: {exc.what}"
            state["trace"].append({"step": 0, "action": "search_corpus", "result": note})
            state["phase"] = "research"
            if checkpoint:
                await checkpoint({**state, "meter": meter})
        if state["phase"] == "research":
            if arm == "C":
                await loop.research(case, state, budget, (lambda st: checkpoint({**st, "meter": meter})) if checkpoint else None)
            else:
                await loop.fixed_search(case, state, budget)
            state["phase"] = "verdict"
            if checkpoint:
                await checkpoint({**state, "meter": meter})
        # 5. verdict (+ escalation on conflict)
        out = await _ask_verdict(case, state, "reason")
        model = settings().model_reason
        if arm == "C" and any(v.verdict in ("MIXED", "CONTRADICTED") for v in out.atoms):
            out = await _ask_verdict(case, state, "audit")
            model = settings().model_audit
        # 6. publish check, in code
        texts = await _texts(state["evidence"])
        docs = {e["document_id"]: e.get("origin_key") or "" for e in state["evidence"] if e.get("document_id")}
        merged = origin.merge([(str(d), k, texts.get(d) or "") for d, k in docs.items()])
        for e in state["evidence"]:  # near-copies of one story share an origin: they confirm it once
            if e.get("document_id"):
                e["origin_key"] = merged.get(str(e["document_id"]), e.get("origin_key"))
        by_ref = {e["ref"]: e for e in state["evidence"]}
        said = locate(case.quote, case.item_text) is not None
        atoms_out, keep, dropped = [], [], []
        given = {v.atom: v for v in out.atoms}
        for i, a in enumerate(case.atoms):
            mv = given.get(i)
            cited = [by_ref[r] for r in (mv.evidence if mv else []) if r in by_ref and by_ref[r]["kind"] != "self"]
            # Evidence the model did not cite may still settle it: the check is on all in-scope passages for the atom.
            pool = {e["ref"]: e for e in cited + [e for e in state["evidence"] if e["atom"] == i and e["kind"] != "self"]}
            ok = []
            for e in pool.values():
                why = check_evidence(e, a, case.names, texts.get(e.get("document_id")))
                (dropped.append({"ref": e["ref"], "why": why}) if why else ok.append(e))
            v, used = decide(a, mv.verdict if mv else "INSUFFICIENT", ok, said)
            atoms_out.append({**a.model_dump(), "verdict": v, "model_verdict": mv.verdict if mv else None,
                              "evidence": [e["ref"] for e in used], "rationale": (mv.rationale if mv else "")[:600]})
            keep += [e for e in ok if e not in keep]
        verdict = combine([x["verdict"] for x in atoms_out])
        result = {"verdict": verdict, "atoms": atoms_out, "dropped": dropped, "stopped": state.get("stopped"),
                  "rationale": out.rationale, "open_question": out.open_question or (
                      None if verdict == "SUPPORTED" else f"Unresolved: {state.get('stopped') or 'no in-scope source found'}")}
        if not persist:
            return {**result, "usd": round(meter["usd"], 5), "trace": state["trace"], "evidence": keep}
        vid = await _persist(case, state, result, out, keep, job_id, model, budget, t0, meter)
        from rejo.harness.gate import apply_verdict

        result["gate"] = await apply_verdict(case.claim_id, vid, verdict)
        result["verification_id"] = vid
        result["usd"] = round(meter["usd"], 5)
        return result
    finally:
        llm.meter.reset(tok_m)
        llm.job_ctx.reset(tok_j)


async def _arm_a(case: Case) -> dict:
    """The flow before the harness: the truth machine's status, read as a verdict."""
    async with session() as s:
        c = await s.get(Claim, case.claim_id)
    v = {"verified": "SUPPORTED", "contradicted": "CONTRADICTED"}.get(c.status or "", "INSUFFICIENT")
    return {"verdict": v, "moves_thesis": (c.status or "") != "unverified", "atoms": [], "usd": 0.0, "evidence": []}


async def _supersede(s, claim_id: int, new_id: int) -> None:
    await s.execute(update(Verification).where(Verification.claim_id == claim_id, Verification.id != new_id,
                                               Verification.superseded_by.is_(None)).values(superseded_by=new_id))


async def _persist(case: Case, state: dict, result: dict, out: VerdictOut, keep: list[dict], job_id, model,
                   budget: Budget, t0: float, meter: dict) -> int:
    verdict = result["verdict"]
    a0 = case.atoms[0] if case.atoms else None
    async with session() as s:
        v = Verification(
            claim_id=case.claim_id, job_id=job_id, verdict=verdict, claim_type=a0.type if a0 else None,
            scope={k: val for k, val in (a0.model_dump() if a0 else {}).items() if k not in ("text", "risks") and val is not None},
            scope_key=scope_key(a0, case.entity_ids) if a0 and len(case.atoms) == 1 else None,
            atoms=result["atoms"], rationale=(out.rationale or "")[:2000], uncertainty=out.uncertainty,
            open_question=(result["open_question"] or None) and result["open_question"][:1000],
            review_at=date.today() + timedelta(days=REVIEW_DAYS[verdict]),
            resolves_at=_date(out.resolves_at) if any(a.type == "forecast" for a in case.atoms) else None,
            arm=case.arm, model=model, policy_version=POLICY_VERSION, search_trace=state["trace"],
            tokens_in=meter["tokens_in"], tokens_out=meter["tokens_out"], tool_calls=budget.tool_calls,
            pages_read=budget.used_pages, duration_ms=int((time.monotonic() - t0) * 1000), usd=round(meter["usd"], 6))
        s.add(v)
        await s.flush()
        for e in keep:
            s.add(EvidenceLink(
                verification_id=v.id, claim_id=case.claim_id, document_id=e.get("document_id"),
                evidence_claim_id=e.get("evidence_claim_id"), url=e.get("url"),
                relation=e["relation"] if e["relation"] in ("supports", "contradicts") else "context", grade=e["fit"],
                exact_quote=e["quote"][:4000], context=(e.get("passage") or "")[:2000], locator=e.get("locator") or {},
                origin_key=e.get("origin_key"), source_kind=e.get("source_kind"),
                published_at=datetime.fromisoformat(e["published_at"]) if e.get("published_at") and len(e["published_at"]) > 10
                else (datetime.combine(date.fromisoformat(e["published_at"]), datetime.min.time(), timezone.utc)
                      if e.get("published_at") else None)))
        await _supersede(s, case.claim_id, v.id)
        await s.commit()
        return v.id


async def _persist_reuse(case: Case, old: Verification, job_id, persist: bool, t0: float, meter: dict) -> dict:
    result = {"verdict": old.verdict, "reused": old.id, "atoms": old.atoms, "usd": round(meter["usd"], 5)}
    if not persist:
        return result
    async with session() as s:
        v = Verification(claim_id=case.claim_id, job_id=job_id, verdict=old.verdict, claim_type=old.claim_type,
                         scope=old.scope, scope_key=old.scope_key, atoms=old.atoms,
                         rationale=f"Same scope as verification #{old.id}: {old.rationale}"[:2000],
                         uncertainty=old.uncertainty, open_question=old.open_question, review_at=old.review_at,
                         arm=case.arm, model=None, policy_version=POLICY_VERSION, search_trace=[], reused_ids=[old.id],
                         duration_ms=int((time.monotonic() - t0) * 1000), usd=round(meter["usd"], 6),
                         tokens_in=meter["tokens_in"], tokens_out=meter["tokens_out"])
        s.add(v)
        await s.flush()
        for e in (await s.scalars(select(EvidenceLink).where(EvidenceLink.verification_id == old.id))).all():
            s.add(EvidenceLink(verification_id=v.id, claim_id=case.claim_id, document_id=e.document_id,
                               evidence_claim_id=e.evidence_claim_id, url=e.url, relation=e.relation, grade=e.grade,
                               exact_quote=e.exact_quote, context=e.context, locator=e.locator, origin_key=e.origin_key,
                               source_kind=e.source_kind, published_at=e.published_at))
        await _supersede(s, case.claim_id, v.id)
        await s.commit()
        vid = v.id
    from rejo.harness.gate import apply_verdict

    result["gate"] = await apply_verdict(case.claim_id, vid, old.verdict)
    result["verification_id"] = vid
    return result

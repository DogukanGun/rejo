"""Question -> cited, audited, monitorable thesis.

  plan (Grok reasoning)      entities, deciding metrics, support + counter searches
  retrieve (code)    hybrid search over scored claims, as-of cutoff for replay
  draft (Grok reasoning)     structured thesis; every statement cites claim ids
  verify (code)      citations must point at retrieved claims; uncited statements dropped
  audit (Grok 4.5)       adversarial check: unsupported, contradicted, overconfident
  priced-in (code)   prediction-market claims, coverage breadth, price move
  persist            thesis + thesis_claims + falsifiers + 'created' event; a revision supersedes, never deletes
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import func, select

from rejo import llm
from rejo.auth import oid
from rejo.db import Claim, Falsifier, Source, Thesis, ThesisClaim, ThesisEvent, session
from rejo.thesis.models import Audit, QueryPlan, ThesisDraft
from rejo.thesis.priced_in import priced_in
from rejo.notes import context as notes_context
from rejo.thesis.retrieve import entity_ids, evidence_block, search_claims

log = logging.getLogger(__name__)

PLAN_SYSTEM = """You plan evidence retrieval for an investment research question about listed companies, sectors or \
the macro, in any GICS sector. Name the entities and the measurable quantities that would decide the question \
(use the industry's own KPIs: e.g. trial readouts and scripts in pharma, NIM and charge-offs in banks, production and \
realised prices in oil & gas, backlog and book-to-bill in aerospace), and write short keyword searches \
(3-6 words each) both for the case and against it. Counter-searches matter as much as support. The desk also covers \
blockchain: chains, DeFi protocols, tokens and stablecoins (name them as commonly written: "Ethereum", "Aave", "Lido", \
"USDC"), measured by TVL, fees, stablecoin supply, staked share, token unlocks and price."""

DRAFT_SYSTEM = """You are a sell-side-grade analyst writing an investment thesis for a research desk that covers every \
sector. Reason along the industry's value chain and in its KPIs (given with the context when known).

You may rely ONLY on the numbered evidence claims provided. Every mechanism step and risk must cite the claim \
ids (#123 -> 123) that support it; a statement you cannot cite does not belong in the thesis — put the missing \
evidence in `gaps` instead. Knowledge from outside the evidence may guide what you look for but never appears as \
fact. Weigh source tier (A/B decide claims; C and social sources are colour) and evidence class (factual > signal > \
opinion).

Counter-evidence carries as much weight as support: list the claims that cut against the thesis honestly. \
Falsifiers must be concrete and monitorable — name the entity, the metric (snake_case, matching metric names \
seen in the evidence where possible), and a threshold when quantitative — so that a future claim can be matched \
against them automatically. If the evidence is too thin for a defensible thesis, say so in `claim`, keep \
confidence low, and list what is missing.

Define the outcome the probability is about: `outcome` says what must be observably true by the horizon for the \
thesis to resolve YES (metric or event, threshold, date), so anyone could check it later; `resolution_metric` names \
the metric when one decides it. Make the thesis a calibrated bet on that outcome: give `probability` (that it is right by the horizon; say 0.55 means you would \
take the bet at even odds with a small edge) and 2-5 `pillars` — the sub-beliefs that must ALL hold — each with its \
own probability and, where possible, the metric that would measure it. Pillars are what new evidence will be scored \
against, so state them so a single fact can clearly support or contradict one.

The evidence includes reported financials (SEC XBRL, tier A) and market expectations (consensus, revisions, \
targets, valuation). Use them: say what the market already expects (consensus growth, estimate revisions, \
valuation) and where the thesis differs — that difference is the variant view. Whenever a pillar or falsifier can \
be measured by reported numbers, use EXACTLY one of these metric names, so rejo checks it automatically every \
quarter and every day: revenue, revenue_growth, revenue_growth_qoq, gross_margin, operating_margin, net_margin, \
net_income, eps_diluted, capex, capex_intensity, fcf_margin, inventory, deferred_revenue, purchase_obligations, \
consensus_revenue_q, consensus_revenue_growth, eps_revision_30d, eps_surprise, target_upside, pe_forward. \
Ratios and growth rates are fractions (0.25 = 25%); money is in the reporting currency, in units (not billions)."""

CRYPTO_DRAFT = """

This question is about blockchain assets (chains, protocols, tokens, stablecoins). The numbers come from rejo's \
on-chain data (DefiLlama, tier B). Reason along the blockchain value chain (base layers -> infrastructure such as \
oracles, bridges and staking -> DeFi -> stablecoins -> apps -> listed on/off-ramps) and name dependencies explicitly \
(which oracle, bridge, collateral or chain an asset relies on). Whenever a pillar or falsifier can be measured on chain, \
use EXACTLY one of these metric names, so rejo checks it automatically every day: price, price_change_7d, vs_avg_20d, \
tvl, tvl_change_7d, fees_7d (for a stablecoin, tvl is its circulating supply). Changes are fractions (-0.2 = down 20%); \
money is in USD units (1.2e9, not 1.2). Name the asset as the falsifier's entity."""

AUDIT_SYSTEM = """You are the adversarial reviewer on an investment committee. Check the draft thesis against \
the evidence claims it was built from. Flag every statement whose cited claims do not actually support it, any \
evidence claim that contradicts the thesis but was not addressed, and overconfidence relative to the evidence \
quality (tiers, evidence class, corroboration). When living notes are given, list in inconsistent_with_notes every \
place where the draft contradicts them without saying why. Be specific and terse."""


async def plan(question: str, enforce_budget: bool = False) -> QueryPlan:
    return await llm.structured(QueryPlan, system=PLAN_SYSTEM, user=f"Research question: {question}",
                                tier="reason", effort="low", max_tokens=4000, enforce_budget=enforce_budget)


async def is_blockchain(ents) -> bool:
    """Mostly blockchain assets in play (chains, protocols, tokens): the draft gets the on-chain metric vocabulary."""
    from rejo.db import Entity

    if not ents:
        return False
    async with session() as s:
        kinds = (await s.execute(select(Entity.industry).where(Entity.id.in_(list(ents))))).scalars().all()
    return sum(k == "blockchain" for k in kinds) * 2 >= len(kinds) > 0


async def quant_evidence(s, ents: list[int], have: set[int], as_of: date | None, per: int = 14) -> list:
    """The numbers for the companies in play: the latest reported quarter and current market expectations."""
    from rejo.db import Entity
    from rejo.quant.publish import MKT_SOURCE, SEC_SOURCE

    from rejo.chain.publish import CHAIN_SOURCE

    tick = (await s.execute(select(Entity.id).where(Entity.id.in_(ents), Entity.ticker.is_not(None) | (Entity.industry == "blockchain"))
                            )).scalars().all()
    out = []
    for eid in tick[:6]:
        q = (select(Claim, Source).join(Source, Source.id == Claim.source_id)
             .where(Claim.source_id.in_([SEC_SOURCE, MKT_SOURCE, CHAIN_SOURCE]), Claim.entity_ids.contains([eid]),
                    Claim.superseded_by.is_(None)))
        if as_of:
            q = q.where(Claim.as_of <= as_of)
        rows = (await s.execute(q.order_by(Claim.as_of.desc(), Claim.id.desc()).limit(60))).all()
        seen: set[str] = set()
        for c, src in rows:  # newest reading per metric
            if c.metric in seen or c.id in have:
                continue
            seen.add(c.metric)
            out.append((c, src))
            if len(seen) >= per:
                break
    return out


def verify_citations(draft: ThesisDraft, allowed: set[int]) -> tuple[ThesisDraft, list[str]]:
    """Strip citations to claims the model was not shown; drop statements left uncited."""
    problems: list[str] = []

    def keep(cited):
        out = []
        for c in cited:
            ids = [i for i in c.claim_ids if i in allowed]
            if len(ids) < len(c.claim_ids):
                problems.append(f"invalid citation(s) {sorted(set(c.claim_ids) - allowed)} in: {c.text[:80]}")
            if ids:
                out.append(c.model_copy(update={"claim_ids": ids}))
            else:
                problems.append(f"uncited statement dropped: {c.text[:80]}")
        return out

    d = draft.model_copy(update={
        "mechanism": keep(draft.mechanism),
        "risks": keep(draft.risks),
        "supporting": [x for x in draft.supporting if x.claim_id in allowed],
        "counter": [x for x in draft.counter if x.claim_id in allowed],
    })
    return d, problems


async def build(question: str, *, as_of: date | None = None, parent: Thesis | None = None,
                extra_context: str = "", audit: bool = True, author: str = "rejo", auto: dict | None = None,
                enforce_budget: bool = False, user_id: int = 0, propose: bool = False, cause: dict | None = None,
                origin: dict | None = None, org_id: int | None = None, private: bool = False) -> Thesis:
    """`enforce_budget=False` lets a user-requested thesis finish past the daily cap; auto-theses pass True.
    `propose=True` (a revision of an analyst's thesis) writes the new version as `proposed`: the parent stays live until
    the analyst approves it (rejo/thesis/review.py). A house thesis (written by rejo itself) is revised directly."""
    from rejo.thesis.access import HOUSE_AUTHORS
    qp = await plan(question, enforce_budget)
    async with session() as s:
        ents = await entity_ids(s, qp.entities)
        rows = await search_claims(s, qp.support_queries + qp.counter_queries + qp.metrics, ents, as_of=as_of)
    if not rows:
        return await _persist_failed(question, as_of, parent, qp, "no evidence retrieved: ingest and extract first",
                                     user_id=parent.user_id if parent else user_id)
    async with session() as s:
        rows = rows + await quant_evidence(s, ents, {c.id for c, _ in rows}, as_of)

    evidence = evidence_block(rows)
    # CAG: the living notes are the curated domain knowledge; the claims stay the citable receipts.
    # A blind replay (as_of) must not see notes written later, so it gets none.
    notes = "" if as_of else await notes_context.for_entities(ents)
    from rejo.autothesis.question import industry_block

    industry = await industry_block(list(ents))
    user = (f"Research question: {question}\n" + (f"Evidence cutoff: {as_of}\n" if as_of else "")
            + (f"\nIndustry value chain and KPIs:\n{industry}\n" if industry else "")
            + (f"\nWhy this is a revision:\n{extra_context}\n" if extra_context else "")
            + (f"\nContext — rejo's living notes on the companies and connections in play (curated summaries; cite the "
               f"claims below, not the notes; if the evidence contradicts a note, say so):\n"
               + llm.source_block(notes, kind="notes") + "\n" if notes else "")
            + f"\nEvidence claims ({len(rows)}):\n" + llm.source_block(evidence, kind="claims"))
    crypto = await is_blockchain(ents)
    draft = await llm.structured(ThesisDraft, system=DRAFT_SYSTEM + (CRYPTO_DRAFT if crypto else ""), user=user, tier="reason",
                                 effort="high", max_tokens=24000, enforce_budget=enforce_budget)
    allowed = {c.id for c, _ in rows}
    draft, problems = verify_citations(draft, allowed)

    audit_res: Audit | None = None
    if audit:
        audit_user = (f"Question: {question}\n\nDraft thesis (JSON):\n{draft.model_dump_json(indent=1)}\n\n"
                      + (f"Living notes (check the draft is consistent with them, or justified where it departs):\n"
                         + llm.source_block(notes, kind="notes") + "\n\n" if notes else "")
                      + f"Evidence:\n" + llm.source_block(evidence, kind="claims"))
        audit_res = await llm.structured(Audit, system=AUDIT_SYSTEM, user=audit_user, tier="audit", effort="high", max_tokens=12000, enforce_budget=enforce_budget)

    n_support = len({x.claim_id for x in draft.supporting})
    confidence = min(draft.confidence, audit_res.adjusted_confidence) if audit_res else draft.confidence
    if n_support < 2 or (audit_res and audit_res.verdict == "unsupported"):
        status = "needs_review"
    elif audit_res and audit_res.verdict == "needs_revision":
        status = "needs_review"
    else:
        status = "active"

    async with session() as s:
        pi = await priced_in(s, ents, as_of)
        from datetime import datetime as _dt, timezone as _tz

        from rejo.beliefs.update import clamp, thesis_p
        from rejo.db import Pillar
        from rejo.evidence.metrics import canonical

        from rejo.beliefs.ledger import _prob

        # The probability is the bet on the outcome; evidence confidence is measured separately (thesis/confidence.py).
        p0 = clamp(_prob(draft.probability) if draft.probability is not None else confidence)
        owner = parent.user_id if parent else user_id
        house = author in HOUSE_AUTHORS
        visibility = parent.visibility if parent else ("house" if house else "private" if private else "org")
        org = parent.org_id if parent else (None if house else (org_id if org_id is not None else oid()))
        t = Thesis(
            question=question, title=draft.title, claim=draft.claim, stance=draft.stance, confidence=confidence,
            p=p0, p_prior=p0, horizon=(_dt.now(_tz.utc).date() + timedelta(days=30 * draft.horizon_months)),
            status="proposed" if (parent and propose) else status, as_of=as_of,
            priced_in={**pi, "model_view": draft.priced_in_view},
            body={"plan": qp.model_dump(), "draft": draft.model_dump(),
                  "audit": audit_res.model_dump() if audit_res else None, "citation_problems": problems,
                  "n_evidence": len(rows), "evidence_ids": [c.id for c, _ in rows], "notes_chars": len(notes), **({"auto": auto} if auto else {}),
                  **({"parent_id": parent.id, "cause": cause or {}, "status_on_approve": status} if parent else {}),
                  **({"origin": origin} if origin else {})},
            author=author, user_id=owner, org_id=org, visibility=visibility, outcome=draft.outcome or None,
            resolution_metric=draft.resolution_metric or None,
            version=(parent.version + 1) if parent else 1,
            lineage_id=(parent.lineage_id or parent.id) if parent else None,
        )
        s.add(t)
        await s.flush()
        if t.lineage_id is None:
            t.lineage_id = t.id
        roles: dict[int, tuple[str, str]] = {}
        for c in draft.mechanism:
            for i in c.claim_ids:
                roles.setdefault(i, ("support", c.text[:200]))
        for x in draft.supporting:
            roles[x.claim_id] = ("support", x.role)
        for x in draft.counter:
            roles[x.claim_id] = ("counter", x.why)
        for c in draft.risks:
            for i in c.claim_ids:
                roles.setdefault(i, ("counter", c.text[:200]))
        for cid, (role, note) in roles.items():
            s.add(ThesisClaim(thesis_id=t.id, claim_id=cid, role=role, note=note))
        for i, pl in enumerate(draft.pillars[:5]):
            s.add(Pillar(thesis_id=t.id, idx=i, text=pl.text, p_prior=clamp(_prob(pl.p)), p=clamp(_prob(pl.p)),
                         entity_ids=await entity_ids(s, pl.entities), metric_key=canonical(pl.metric)[0] if pl.metric else None))
        for f in draft.falsifiers:
            s.add(Falsifier(thesis_id=t.id, description=f.description, entities=f.entities,
                            entity_ids=await entity_ids(s, f.entities), metric=f.metric, comparator=f.comparator,
                            threshold=f.threshold, effect=f.effect))
        s.add(ThesisEvent(thesis_id=t.id, kind="revised" if parent else "created",
                          detail=f"{len(rows)} evidence claims, {n_support} supporting, {len(draft.counter)} counter"))
        if parent and not propose:
            await supersede(s, parent.id, t.id)
        await s.commit()
        await s.refresh(t)
    log.info("thesis %s (%s): %s", t.id, status, t.title)
    return t


async def supersede(s, parent_id: int, new_id: int) -> None:
    p = await s.get(Thesis, parent_id)
    p.superseded_by, p.status = new_id, "superseded"
    await s.execute(Falsifier.__table__.update().where(Falsifier.thesis_id == parent_id).values(status="retired"))


async def revise(thesis_id: int, extra: str = "", author: str | None = None, auto: dict | None = None,
                 enforce_budget: bool = False, propose: bool | None = None) -> Thesis:
    """New version that must account for every unreviewed event since the last one. An analyst's thesis gets a
    proposed version to approve; rejo's own (house) theses are revised in place."""
    from rejo.db import BeliefUpdate

    async with session() as s:
        old = await s.get(Thesis, thesis_id)
        propose = old.visibility != "house" if propose is None else propose
        moved = (await s.scalars(select(BeliefUpdate.id).where(BeliefUpdate.thesis_id == thesis_id,
                                                              BeliefUpdate.source.in_(["evidence", "kill_fact"]))
                                 .order_by(BeliefUpdate.id.desc()).limit(50))).all()
        events = (await s.execute(
            select(ThesisEvent, Claim, Falsifier).join(Claim, Claim.id == ThesisEvent.claim_id, isouter=True)
            .join(Falsifier, Falsifier.id == ThesisEvent.falsifier_id, isouter=True)
            .where(ThesisEvent.thesis_id == thesis_id, ThesisEvent.reviewed.is_(False),
                   ThesisEvent.kind.in_(["kill_risk", "revise", "strengthen"])))).all()
        context = "\n".join(
            f"- {ev.kind}: falsifier '{f.description if f else '?'}' matched by claim #{c.id if c else '?'}: "
            f"{c.text if c else ''} ({ev.detail})" for ev, c, f in events) or "- periodic refresh"
        context = f"Previous thesis v{old.version}: {old.claim}\nNew evidence since:\n{context}" + (f"\n{extra}" if extra else "")
        cause = {"event_ids": [ev.id for ev, _, _ in events], "belief_update_ids": list(moved)}
        if not propose:  # house theses: the events are accounted for now; analysts' are at approval
            for ev, _, _ in events:
                ev.reviewed = True
        await s.commit()
    return await build(old.question, parent=old, extra_context=context, as_of=old.as_of, author=author or old.author,
                       auto=auto, enforce_budget=enforce_budget, propose=propose, cause=cause)


async def _persist_failed(question, as_of, parent, qp, reason, user_id: int = 0) -> Thesis:
    async with session() as s:
        t = Thesis(question=question, status="failed", as_of=as_of, title="(no thesis)", claim=reason, user_id=user_id,
                   org_id=parent.org_id if parent else oid(), visibility=parent.visibility if parent else "private",
                   body={"plan": qp.model_dump(), "error": reason})
        s.add(t)
        await s.commit()
        await s.refresh(t)
        t.lineage_id = t.id
        await s.commit()
        return t


async def counts() -> dict:
    async with session() as s:
        return {"claims": await s.scalar(select(func.count()).select_from(Claim)),
                "recent": await s.scalar(select(func.count()).select_from(Claim).where(
                    Claim.as_of >= date.today() - timedelta(days=30)))}


async def backfill_evidence() -> dict:
    """Theses written before body.evidence_ids existed recorded only how many claims were searched. Rebuild the list by
    re-running the stored search plan at the thesis's evidence cutoff; the cited claims are always included. The corpus
    has grown since, so the list is marked reconstructed rather than presented as the original search."""
    stats = {"theses": 0, "skipped": 0}
    async with session() as s:
        rows = (await s.scalars(select(Thesis).where(Thesis.body.is_not(None)))).all()
        for t in rows:
            b = dict(t.body or {})
            qp = b.get("plan")
            if b.get("evidence_ids") is not None or not qp:
                stats["skipped"] += 1
                continue
            ents = await entity_ids(s, qp.get("entities") or [])
            found = await search_claims(s, (qp.get("support_queries") or []) + (qp.get("counter_queries") or [])
                                        + (qp.get("metrics") or []), ents, as_of=t.as_of)
            found = found + await quant_evidence(s, ents, {c.id for c, _ in found}, t.as_of)
            cited = set((await s.scalars(select(ThesisClaim.claim_id).where(ThesisClaim.thesis_id == t.id))).all())
            ids = [c.id for c, _ in found]
            ids += sorted(cited - set(ids))
            t.body = {**b, "evidence_ids": ids, "evidence_reconstructed": True}
            stats["theses"] += 1
        await s.commit()
    return stats

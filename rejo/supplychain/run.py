"""Research one company's supply web end to end, store it with receipts, mirror verified links into the graph, and
schedule the whole universe under the research budget."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo import events, llm
from rejo.config import settings
from rejo.db import Entity, EntityLink, ResearchRun, SupplyRelation, session
from rejo.evidence.entities import Resolver, normalise
from rejo.supplychain import agent, quality, sources, verify
from rejo.supplychain.categories import canonical
from rejo.supplychain.quality import Party

log = logging.getLogger("rejo.supplychain")
GROUP = 2            # categories per web_search call
MAX_DOCS = 6
DOC_ROWS = 400       # rows taken from one supplier-list document
TIER2 = 3            # suppliers researched one level deeper per company
LISTY = re.compile(r"supplier|mill|refiner|factor|co-?man|co-?pack|sourc|traceab|list", re.I)
RANK = {"sole": 3, "major": 2, "minor": 1, "unknown": 0}
FORWARDERS = ("logistics", "freight", "forwarding", "shipping agency", "expeditors", "kuehne", "dhl global", "db schenker",
              "c.h. robinson", "maersk", "msc mediterranean", "cma cgm", "hapag", "evergreen marine", "ups supply chain")


PLACE = re.compile(r"^[A-Z][\w .'-]+,\s*[A-Z]{2}\b|\((USA|US|UK)\)\s*$|^(unknown|n/?a|various|other|confidential)$", re.I)


def _is_forwarder(name: str, kind: str) -> bool:
    return kind == "customs" and any(f in name.lower() for f in FORWARDERS)


# Generic stand-ins a source uses instead of naming a company ("third parties", "Unnamed raw material suppliers").
PLACEHOLDER = re.compile(
    r"^(the )?((other|key|multiple|several|various|external|local|third[- ]party|contract|raw[- ]material) )?"
    r"(suppliers?|vendors?|partners?|customers?|distributors?|manufacturers?|subcontractors?|service providers?|third[- ]part(y|ies)|others?)$"
    r"|^(unnamed|undisclosed|unidentified|anonymous)\b", re.I)


def _bad_name(name: str) -> bool:
    """Places, placeholders and fragments are not companies."""
    n = name.strip()
    return len(n) < 3 or bool(PLACE.search(n)) or bool(PLACEHOLDER.search(n)) or n.lower() in {"the company"}


async def _resolve(s, res: Resolver, name: str, ticker: str | None, country: str | None, domain: str | None) -> int | None:
    eid = await res.resolve(name, "company", ticker)
    if eid:
        e = await s.get(Entity, eid)
        if e and not e.in_universe:  # enrich research-only companies; never touch universe rows
            e.country = e.country or country
            e.domain = e.domain or (domain or None)
            e.kind = "company" if e.kind in ("org", "company") else e.kind
            e.meta = {**(e.meta or {}), "listing": (e.meta or {}).get("listing") or ("listed" if ticker else "private"),
                      "via": "supply research"}
    return eid


async def _party(s, eid: int) -> Party:
    e = await s.get(Entity, eid)
    return Party(eid, e.domain if e else None, e.cik if e else None)


async def _store(s, buyer: int, supplier: int, relation: str, category: str | None, what: str | None,
                 importance: str, share: float | None, shipments: int | None, ev: dict, found_for: int | None = None) -> None:
    """Upsert one relation, merging receipts by URL; the status is the best receipt's. Each receipt keeps whose document
    it is (found_for: the company being researched; stated_as: the relation as the source put it)."""
    if buyer == supplier:
        return
    ev = {**ev, "found_for": found_for, "stated_as": relation}
    rel = "supplier" if relation == "customer" else relation
    row = await s.scalar(select(SupplyRelation).where(SupplyRelation.buyer_id == buyer, SupplyRelation.supplier_id == supplier,
                                                      SupplyRelation.relation == rel))
    if row is None:
        row = SupplyRelation(buyer_id=buyer, supplier_id=supplier, relation=rel, evidence=[], status="unverified")
        s.add(row)
    evs = [x for x in (row.evidence or []) if x.get("url") != ev["url"]] + [ev]
    row.evidence = evs
    row.category = canonical(category, what, ev.get("url")) if row.category in (None, "Other") else row.category
    row.what = row.what or what
    if RANK.get(importance, 0) > RANK.get(row.importance or "unknown", 0):
        row.importance = importance
    row.share = row.share or share
    row.shipments = max(row.shipments or 0, shipments or 0) or None
    best = "verified" if any(x.get("verified") for x in evs) else "cited" if any(x.get("cited") for x in evs) else "unverified"
    row.status = best
    if best == "verified":
        row.last_verified = datetime.now(timezone.utc)
    bp, sp = await _party(s, buyer), await _party(s, supplier)
    row.disclosure, row.disclosed_by, row.evidence = quality.classify(evs, bp, sp, found_for)
    row.source_date = row.source_date or datetime.now(timezone.utc).date()


async def _mirror(s, buyer: int) -> int:
    """Verified relations become graph links (origin 'research'), replacing model proposals for the same pair."""
    rows = (await s.execute(text("""SELECT supplier_id, buyer_id, coalesce(what, category, ''), disclosure, last_verified
        FROM supply_relations WHERE (buyer_id = :b OR supplier_id = :b) AND status = 'verified'"""), {"b": buyer})).all()
    n = 0
    for src, dst, what, disc, checked in rows:
        q = await s.execute(insert(EntityLink).values(src=src, dst=dst, kind="supplier_of", weight=0.6, origin="research",
                                                      note=what[:200], evidence_claim_ids=[], disclosure=disc,
                                                      last_verified=checked).on_conflict_do_update(
            constraint="uq_entity_link", set_={"origin": "research", "note": what[:200], "disclosure": disc,
                                               "last_verified": checked},
            where=text("entity_links.origin IN ('proposed', 'co_mention', 'research')")))
        n += q.rowcount or 0
    return n


async def _verify_found(client, e, aliases, f: agent.Found) -> dict:
    page = await sources.fetch_text(client, f.url)
    own = verify.own_domain(f.url, e.domain)
    ok, snip = verify.check(page, f.company, e.name, aliases, own_document=own and f.relation != "customer")
    return {"url": f.url, "quote": f.quote[:500], "source_kind": f.source_kind, "verified": ok, "snippet": snip,
            "cited": page is None, "fetched_at": datetime.now(timezone.utc).isoformat()}


async def research(eid: int, tier: int = 1, cap: float | None = None) -> dict:
    """Research one company. tier=2 is the lighter pass used for a supplier of a researched company."""
    cap = cap or settings().research_company_cap_usd
    used = [0.0]   # this company's search spend; companies run in parallel, so the shared daily ledger can't tell them apart

    async def search(client, prompt, **kw):
        out, usd, cited = await agent.web_search(client, prompt, **kw)
        used[0] += usd
        return out, usd, cited
    stats = {"relations": 0, "verified": 0, "cited": 0, "docs": 0, "doc_rows": 0, "filed": 0, "calls": 0}
    async with session() as s:
        e = await s.get(Entity, eid)
        run = ResearchRun(entity_id=eid, tier=tier)
        s.add(run)
        await s.commit()
        run_id = run.id
        aliases = [a for (a,) in (await s.execute(text("SELECT alias FROM entity_aliases WHERE entity_id = :e"), {"e": eid})).all()]
    found: list[agent.Found] = []
    docs: list[agent.Doc] = []
    filed_evidence: list[tuple] = []
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
            if tier == 1:
                ar = await sources.annual_report(client, e.cik)
                p = await agent.plan(e, ar["excerpt"] if ar else None)
                for fr in p.filed:
                    if ar:
                        filed_evidence.append((fr, ar["url"]))
                cats = p.categories
                # Dedicated passes: the company's own supplier-list documents, then import (bill-of-lading) records.
                for prompt in (agent.DOCS_PROMPT, agent.CUSTOMS_PROMPT):
                    out, _, _ = await search(client, prompt.format(name=e.name, ticker=e.ticker or ""), max_searches=8)
                    stats["calls"] += 1
                    found += out.relations
                    docs += out.documents
                for i in range(0, len(cats), GROUP):
                    if used[0] >= cap:
                        stats["stopped"] = "company cap"
                        break
                    out, _, _ = await search(client, agent.search_prompt(e, cats[i:i + GROUP]))
                    stats["calls"] += 1
                    found += out.relations
                    docs += out.documents
            else:
                out, _, _ = await search(client, agent.TIER2_PROMPT.format(name=e.name, country=e.country or ""), max_searches=6)
                stats["calls"] += 1
                found += out.relations

            # Supplier-list documents the company publishes: a cheap model lists the named suppliers, and code keeps
            # only names that appear verbatim in the document.
            doc_rows: list[tuple[agent.ListedSupplier, agent.Doc]] = []
            via_search = 0
            for d in list({d.url: d for d in docs}.values())[:MAX_DOCS * 2]:
                if stats["docs"] >= MAX_DOCS:
                    break
                page = await sources.fetch_text(client, d.url)
                if page is None and verify.own_domain(d.url, e.domain) and via_search < 3 and LISTY.search(f"{d.title} {d.url}"):
                    # The company's own list, but its site refuses identified crawlers (we never bypass that): the search
                    # tool reads it, and its suppliers are stored as cited, not as verified by us.
                    out, _, _ = await search(client, agent.DOC_VIA_SEARCH.format(
                        name=e.name, url=d.url, category=d.category or "supplier list"), max_searches=3)
                    stats["calls"] += 1
                    via_search += 1
                    found += [f.model_copy(update={"url": d.url, "source_kind": "supplier_list"}) for f in out.relations]
                    continue
                if not page or not (verify.own_domain(d.url, e.domain) or normalise(e.name) in page.lower()):
                    continue
                try:
                    read = await agent.read_document(e.name, d.title, page)
                except llm.BudgetExceeded:
                    raise
                except Exception as exc:  # a bad document is skipped, the company's research goes on
                    log.info("document %s: %s", d.url, exc)
                    continue
                if not read.is_supplier_list:
                    continue
                low = re.sub(r"\s+", " ", page.lower())
                rows = [x for x in read.suppliers if len(x.name) >= 3 and re.sub(r"\s+", " ", x.name.lower()) in low][:DOC_ROWS]
                if rows:
                    stats["docs"] += 1
                    d.category = d.category or read.category
                    doc_rows += [(x, d) for x in rows]
            sem = asyncio.Semaphore(6)

            async def ver(f):
                async with sem:
                    return f, await _verify_found(client, e, aliases, f)

            checked = await asyncio.gather(*(ver(f) for f in found if f.url.startswith("http") and not _bad_name(f.company)
                                             and not _is_forwarder(f.company, f.source_kind)))
            filed_pages = {}
            for fr, url in filed_evidence:
                filed_pages[url] = filed_pages.get(url) or await sources.fetch_text(client, url)

        async with session() as s:
            res = Resolver(s)
            for f, ev in checked:
                sid = await _resolve(s, res, f.company, f.ticker, f.country, f.domain)
                if not sid:
                    continue
                buyer, supplier = (sid, eid) if f.relation == "customer" else (eid, sid)
                await _store(s, buyer, supplier, f.relation, f.category, f.what, f.importance, f.share, f.shipments, ev, found_for=eid)
                stats["relations"] += 1
                stats["verified"] += ev["verified"]
                stats["cited"] += ev["cited"]
            for r, d in doc_rows:
                if _bad_name(r.name):
                    continue
                sid = await _resolve(s, res, r.name, None, r.country, None)
                if not sid:
                    continue
                what = r.what or (f"via {r.parent}" if r.parent else None) or d.title[:80]
                await _store(s, eid, sid, "supplier", d.category, what, "unknown", None, None,
                             {"url": d.url, "quote": f"Listed in {d.title or 'the company supplier list'}: {r.name}"[:300],
                              "source_kind": "supplier_list", "verified": True, "cited": False, "snippet": r.name,
                              "fetched_at": datetime.now(timezone.utc).isoformat()}, found_for=eid)
                stats["doc_rows"] += 1
            for fr, url in filed_evidence:
                ok, snip = verify.check(filed_pages.get(url), fr.counterparty, e.name, aliases, own_document=True)
                sid = await _resolve(s, res, fr.counterparty, None, None, None)
                if not sid or not ok:
                    continue
                buyer, supplier = (sid, eid) if fr.relation == "customer" else (eid, sid)
                await _store(s, buyer, supplier, fr.relation, "filing", fr.what, "major" if (fr.share or 0) >= 0.1 else "unknown",
                             fr.share, None, {"url": url, "quote": fr.quote[:500], "source_kind": "filing", "verified": True,
                                              "cited": False, "snippet": snip, "fetched_at": datetime.now(timezone.utc).isoformat()},
                             found_for=eid)
                stats["filed"] += 1
            await s.flush()
            stats["links"] = await _mirror(s, eid)
            run = await s.get(ResearchRun, run_id)
            run.finished_at, run.status, run.stats = datetime.now(timezone.utc), "done", stats
            run.usd = round(used[0], 4)
            await s.commit()
        await events.publish("supply.researched", entity_id=eid, **{k: v for k, v in stats.items() if isinstance(v, int)})
    except llm.BudgetExceeded as exc:
        await _fail(run_id, "budget", str(exc), used[0])
        raise
    except Exception as exc:
        log.exception("research %s failed", eid)
        await _fail(run_id, "error", f"{type(exc).__name__}: {exc}"[:500], used[0])
        return {"error": str(exc), **stats}
    if tier == 1:
        await _tier2(eid)
    return stats


async def _fail(run_id: int, status: str, err: str, usd: float) -> None:
    async with session() as s:
        run = await s.get(ResearchRun, run_id)
        run.finished_at, run.status, run.error = datetime.now(timezone.utc), status, err
        run.usd = round(usd, 4)
        await s.commit()


async def _tier2(eid: int) -> None:
    """One level deeper for the company's most important suppliers, each researched at most once per refresh window.
    Breadth first: while some covered companies have no first pass yet, the budget goes to them, not to depth."""
    since = datetime.now(timezone.utc) - timedelta(days=settings().research_refresh_days)
    if await due(1):
        return
    async with session() as s:
        rows = (await s.execute(text("""
            SELECT r.supplier_id FROM supply_relations r JOIN entities e ON e.id = r.supplier_id
            WHERE r.buyer_id = :b AND r.status = 'verified' AND r.relation IN ('supplier','co_manufacturer')
              AND NOT EXISTS (SELECT 1 FROM research_runs x WHERE x.entity_id = r.supplier_id AND x.started_at > :since)
            ORDER BY CASE r.importance WHEN 'sole' THEN 3 WHEN 'major' THEN 2 WHEN 'minor' THEN 1 ELSE 0 END DESC,
                     jsonb_array_length(r.evidence) DESC, e.in_universe DESC LIMIT :n"""), {"b": eid, "since": since, "n": TIER2})).all()
    for (sid,) in rows:
        try:
            await research(sid, tier=2, cap=0.35)
        except llm.BudgetExceeded:
            return


async def due(limit: int = 50) -> list[int]:
    """Universe companies not researched within the refresh window: the lens first, then by market cap."""
    from rejo.api.lens import current

    since = datetime.now(timezone.utc) - timedelta(days=settings().research_refresh_days)
    async with session() as s:
        lens = await current(s)
        rows = (await s.execute(text("""
            SELECT e.id FROM entities e WHERE e.in_universe AND NOT EXISTS (
              SELECT 1 FROM research_runs r WHERE r.entity_id = e.id AND r.tier = 1 AND r.started_at > :since AND r.status = 'done')
              -- a failed company is retried once, then left for the next refresh window
              AND (SELECT count(*) FROM research_runs r WHERE r.entity_id = e.id AND r.tier = 1 AND r.started_at > :since AND r.status = 'error') < 2
            ORDER BY (CAST(:lids AS int[]) IS NOT NULL AND e.id = ANY(CAST(:lids AS int[]))) DESC, e.market_cap DESC NULLS LAST
            LIMIT :n"""), {"since": since, "lids": lens.ids, "n": limit})).all()
    return [r[0] for r in rows]


async def tick(max_companies: int = 6) -> dict:
    """Research the next companies until the daily research budget is spent, RESEARCH_CONCURRENCY at a time."""
    if not settings().research_enabled:
        return {"disabled": True}
    out = {"done": [], "stopped": None}
    sem = asyncio.Semaphore(max(1, settings().research_concurrency))

    async def one(eid: int) -> None:
        async with sem:
            if out["stopped"]:
                return
            try:
                st = await research(eid)
                out["done"].append({"entity_id": eid, **{k: v for k, v in st.items() if k in ("relations", "verified", "doc_rows")}})
            except llm.BudgetExceeded:
                out["stopped"] = "research budget"

    await asyncio.gather(*(one(eid) for eid in await due(max_companies)))
    return out

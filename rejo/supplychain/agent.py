"""The supply-chain research agent for one company.

Round 1 (cheap model, no web): from the company profile, its industry's value chain and the supply-relevant paragraphs
of its latest annual report, plan the categories to research and take the relations the filing itself states.
Round 2 (Grok + web_search): one call per group of categories; every relation must come with a URL and a quote, and
the agent also returns supplier-list documents the company publishes.
Round 3 (code): fetch every supplier-list document and take every row; fetch every cited page and verify the relation.
All spend is booked on the separate 'research' ledger with a per-company ceiling."""

from __future__ import annotations

import json
import logging
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from rejo import llm
from rejo.config import settings
from rejo.industry.chains import BY_SLUG

log = logging.getLogger("rejo.supplychain")
XAI_URL = "https://api.x.ai/v1/responses"
Relation = Literal["supplier", "co_manufacturer", "distributor", "licensor", "jv", "service", "customer"]


class Category(BaseModel):
    category: str = Field(description="short category, e.g. 'cocoa & chocolate', 'packaging', 'co-manufacturing'")
    hint: str = Field(description="what to look for: materials, services or partner types, a few words")


class FiledRelation(BaseModel):
    counterparty: str
    relation: Relation
    what: str
    share: float | None = Field(None, description="share of revenue or purchases if the filing states it, 0-1")
    quote: str = Field(description="verbatim sentence from the filing")


class Plan(BaseModel):
    categories: list[Category] = Field(description="5-9 categories that together cover the company's supply base and key customers")
    filed: list[FiledRelation] = Field(default_factory=list, description="named counterparties the filing excerpt states")


PLAN_SYSTEM = """You plan a deep supply-chain research for a listed company: which supplier, manufacturing-partner,
logistics, service and customer categories matter for its business. Use its industry value chain and the annual-report
excerpt. Also list every named counterparty (supplier, co-packer, bottler, distributor, major customer with its share)
that the excerpt itself states, with the verbatim sentence. Do not invent names. Acquisitions, divestitures,
subsidiaries, brands the company owns and equity investments are NOT counterparties: leave them out."""


class Found(BaseModel):
    company: str
    ticker: str | None = None
    country: str | None = None
    domain: str | None = None
    relation: Relation = "supplier"
    category: str | None = None
    what: str | None = None
    importance: Literal["sole", "major", "minor", "unknown"] = "unknown"
    share: float | None = None
    shipments: int | None = None
    url: str
    quote: str = ""
    source_kind: Literal["filing", "supplier_list", "customs", "press", "news", "sustainability", "web"] = "web"


    @field_validator("relation", mode="before")
    @classmethod
    def _rel(cls, v):
        v = str(v or "supplier").lower()
        for k, rx in (("customer", "customer|buyer|retailer"), ("co_manufacturer", "co.?man|co.?pack|contract manuf|bottl"),
                      ("distributor", "distribut"), ("licensor", "licen"), ("jv", "joint|jv"), ("service", "service|logistic")):
            if re.search(rx, v):
                return k
        return "supplier"

    @field_validator("importance", mode="before")
    @classmethod
    def _imp(cls, v):
        v = str(v or "unknown").lower()
        return "sole" if "sole" in v or "exclusive" in v else "major" if v in ("major", "high", "key", "primary", "main", "critical", "strategic") \
            else "minor" if v in ("minor", "low", "small", "secondary") else "unknown"

    @field_validator("source_kind", mode="before")
    @classmethod
    def _kind(cls, v):
        v = str(v or "web").lower()
        return v if v in ("filing", "supplier_list", "customs", "press", "news", "sustainability", "web") else \
            "customs" if "import" in v or "lading" in v else "press" if "release" in v else "web"

    @field_validator("share", "shipments", mode="before")
    @classmethod
    def _num(cls, v):
        if v in (None, "", "null"):
            return None
        try:
            x = float(str(v).replace("%", "").replace(",", ""))
        except ValueError:
            return None
        return x / 100 if x > 1 and "%" in str(v) else x


class Doc(BaseModel):
    url: str
    title: str = ""
    category: str | None = None


class SearchOut(BaseModel):
    relations: list[Found] = Field(default_factory=list)
    documents: list[Doc] = Field(default_factory=list)


SEARCH_PROMPT = """Research the real business relationships of {name} ({ticker}), {sector} / {sub}, HQ {country}.
Focus on these categories:
{cats}

Find as many named counterparties as you can, small and large, private and listed, worldwide: ingredient and material
suppliers, packaging converters, co-manufacturers and co-packers, bottlers and franchisees, contract manufacturers,
equipment and technology vendors, logistics providers, distributors and its biggest customers. Search press releases,
the company's own supplier/sourcing disclosures and sustainability reports, supplier-award pages, trade press,
contract announcements, and import/shipping-record pages (bill-of-lading data such as ImportYeti, Panjiva, Volza).

Rules: acquisitions, subsidiaries, brands it owns and investments are not relations. Every relation needs the URL of a page that states it and a short verbatim quote from that page. Skip
competitors, investors, charities and generic industry lists that do not name {name}. Also list any documents
{name} itself publishes that list its suppliers, mills, farms, factories or co-manufacturers (PDF or web pages).

Answer with ONE JSON object only:
{{"relations": [{{"company": "...", "ticker": null, "country": "...", "domain": "...", "relation": "supplier|co_manufacturer|distributor|licensor|jv|service|customer",
  "category": "...", "what": "...", "importance": "sole|major|minor|unknown", "share": null, "shipments": null,
  "url": "...", "quote": "...", "source_kind": "filing|supplier_list|customs|press|news|sustainability|web"}}],
 "documents": [{{"url": "...", "title": "...", "category": "..."}}]}}
Up to {n} relations."""


def _json(text: str) -> dict | None:
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S) or re.search(r"(\{.*\})", text, re.S)
    if not m:
        return None
    raw = m.group(1)
    for attempt in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    return None


async def web_search(client: httpx.AsyncClient, prompt: str, *, max_searches: int = 12) -> tuple[SearchOut, float, list[str]]:
    """One Grok Responses call with the web_search tool. Returns parsed output, cost and the URLs it cited."""
    s = settings()
    if await llm.spent_today("research") >= s.research_daily_budget_usd:
        raise llm.BudgetExceeded("research daily budget spent")
    payload = {"model": s.model_bulk, "input": [{"role": "user", "content": prompt}],
               "tools": [{"type": "web_search"}], "max_tool_calls": max_searches, "store": False}
    r = await client.post(XAI_URL, json=payload, headers={"Authorization": f"Bearer {s.xai_api_key}"}, timeout=400)
    if r.status_code == 400 and "max_tool_calls" in r.text:
        payload.pop("max_tool_calls")
        r = await client.post(XAI_URL, json=payload, headers={"Authorization": f"Bearer {s.xai_api_key}"}, timeout=400)
    r.raise_for_status()
    data = r.json()
    usd = float((data.get("usage") or {}).get("cost_in_usd_ticks") or 0) / llm.TICKS_PER_USD
    await llm.book("research_search", usd)
    from rejo.harness.tools import _audit_tool

    await _audit_tool("research_web_search", payload, usd, None)
    text, cited = "", []
    for item in data.get("output", []) or []:
        for c in item.get("content", []) or []:
            if c.get("type") == "output_text":
                text += c.get("text", "")
                cited += [a.get("url", "") for a in c.get("annotations", []) or [] if a.get("type") == "url_citation"]
    cited += [c if isinstance(c, str) else c.get("url", "") for c in data.get("citations") or []]
    parsed = _json(text) or {}
    rels, docs = [], []
    for x in parsed.get("relations") or []:
        try:
            rels.append(Found.model_validate({k: v for k, v in x.items() if v is not None or k in ("ticker", "share")}))
        except ValidationError:
            continue
    for d in parsed.get("documents") or []:
        try:
            docs.append(Doc.model_validate(d))
        except ValidationError:
            continue
    return SearchOut(relations=rels, documents=docs), usd, [u for u in cited if u]


async def plan(e, excerpt: str | None) -> Plan:
    ind = BY_SLUG.get(e.industry or "")
    chain = f"{ind.name}: {' -> '.join(ind.stages)}" if ind else (e.sub_industry or "")
    user = (f"Company: {e.name} ({e.ticker}) · {e.sector} / {e.sub_industry} · {e.country}\nIndustry value chain: {chain}\n"
            f"Summary: {(e.meta or {}).get('summary', '')[:1200]}\n\n"
            + (llm.source_block(excerpt[:20000], kind="annual report excerpt") if excerpt else "No annual report available."))
    return await llm.structured(Plan, system=PLAN_SYSTEM, user=user, tier="bulk", effort="low", max_tokens=4000, ledger="research")


def search_prompt(e, cats: list[Category], n: int = 40) -> str:
    return SEARCH_PROMPT.format(name=e.name, ticker=e.ticker or "private", sector=e.sector or "", sub=e.sub_industry or "",
                                country=e.country or "", n=n, cats="\n".join(f"- {c.category}: {c.hint}" for c in cats))


TIER2_PROMPT = """List the most important named suppliers, raw-material sources and manufacturing partners of {name}
({country}). Small and large, private and listed. Every relation needs a URL that states it and a short verbatim quote.
Answer with ONE JSON object only: {{"relations": [{{"company": "...", "country": "...", "relation": "supplier", "category": "...",
"what": "...", "importance": "unknown", "url": "...", "quote": "...", "source_kind": "web"}}], "documents": []}}  Up to 20."""


class ListedSupplier(BaseModel):
    name: str = Field(description="one company name exactly as written in the document")
    country: str | None = None
    parent: str | None = Field(None, description="parent group if the document gives one")
    what: str | None = Field(None, description="what it supplies, if the document says")


class DocRead(BaseModel):
    is_supplier_list: bool = Field(description="true only if this document names the company's own suppliers, mills, farms, "
                                               "co-manufacturers or factories (not a specification, manual, policy or report prose)")
    category: str | None = None
    suppliers: list[ListedSupplier] = Field(default_factory=list)


DOC_SYSTEM = """You read a document published by a company and list the supplier companies it names: one row per company,
the name copied exactly as written. Table rows often run several names together; split them into separate companies.
If the document is a specification, quality manual, EDI guide, policy or general report that does not list named
suppliers, set is_supplier_list=false and return no rows."""


async def read_document(company: str, title: str, text: str) -> DocRead:
    """Cheap model pass over a supplier-list document, in chunks; names are verified against the text by the caller."""
    out = DocRead(is_supplier_list=False)
    for i in range(0, min(len(text), 120_000), 12_000):
        chunk = text[i:i + 12_000]
        try:
            r = await llm.structured(DocRead, system=DOC_SYSTEM, tier="bulk", effort="low", max_tokens=16000, ledger="research",
                                     user=f"Company: {company}\nDocument: {title}\n\n" + llm.source_block(chunk, kind="document"))
        except llm.BudgetExceeded:
            raise
        except llm.LLMError as exc:  # one unreadable chunk does not sink the document
            log.info("document chunk %s: %s", i, exc)
            continue
        if i == 0 and not r.is_supplier_list:
            return r
        out.is_supplier_list = True
        out.category = out.category or r.category
        out.suppliers += r.suppliers
    return out


DOCS_PROMPT = """Find documents and pages that {name} ({ticker}) itself publishes which LIST its suppliers by name:
palm-oil mill lists, cocoa / coffee / sugar / dairy / soy / paper supplier or traceability lists, packaging supplier
lists, factory or manufacturing-site lists, co-manufacturer / co-packer / bottler lists, supplier-award winners,
supplier diversity listings, responsible-sourcing data downloads (often PDF or XLSX on the company's own domain).
Also give named relations you see while searching.
Answer with ONE JSON object only: {{"documents": [{{"url": "...", "title": "...", "category": "..."}}],
"relations": [{{"company": "...", "country": "...", "relation": "supplier", "category": "...", "what": "...",
"importance": "unknown", "url": "...", "quote": "...", "source_kind": "supplier_list|sustainability|press|web"}}]}}
Up to 15 documents."""

CUSTOMS_PROMPT = """Search public US import / bill-of-lading record pages (ImportYeti, ImportInfo, Panjiva, Volza,
ImportGenius, Seair, TradeInt and similar) for shipments received by {name} or its subsidiaries. List the overseas
shippers (suppliers), what they ship (HS description) and the shipment count when shown. Skip freight forwarders and
logistics companies. Every relation needs the URL of the record page and a short verbatim quote.
Answer with ONE JSON object only: {{"relations": [{{"company": "...", "country": "...", "relation": "supplier",
"category": "imports", "what": "...", "importance": "unknown", "shipments": null, "url": "...", "quote": "...",
"source_kind": "customs"}}], "documents": []}}  Up to 40."""


DOC_VIA_SEARCH = """Open this document published by {name}: {url}
List every supplier, mill, refinery, factory or co-manufacturer company it names, copied exactly as written, with country
when given. Do not add companies that are not in the document. Answer with ONE JSON object only:
{{"relations": [{{"company": "...", "country": "...", "relation": "supplier", "category": "{category}", "what": "...",
"importance": "unknown", "url": "{url}", "quote": "listed in the document", "source_kind": "supplier_list"}}], "documents": []}}
Up to 150."""

"""The harness's tools. Code runs them; the model only chooses which to call. A tool returns compact observations
(passages, not whole pages) so the model reads what matters and the cost stays per claim, not per page."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import httpx
from sqlalchemy import select

from rejo import llm
from rejo.config import settings
from rejo.db import Item, LLMCall, session
from rejo.evidence.extract import locate
from rejo.harness.budget import LEDGER

log = logging.getLogger("rejo.harness")
XAI_URL = "https://api.x.ai/v1/responses"
WINDOW = 900        # characters per passage
MAX_PASSAGES = 3


# --------------------------------------------------------------------------- corpus
@dataclass
class CorpusHit:
    claim_id: int
    text: str
    quote: str
    source: str
    channel: str
    tier: str | None
    as_of: date
    url: str
    item_kind: str
    status: str | None
    primary: bool


async def search_corpus(queries: list[str], entity_ids: list[int], *, exclude_item: int | None = None,
                        as_of: date | None = None, cap: int = 12) -> list[CorpusHit]:
    """Existing claims first (step 2 of the note: check what we already have before searching outside)."""
    from rejo.harness.gate import is_primary
    from rejo.thesis.retrieve import search_claims

    async with session() as s:
        rows = await search_claims(s, queries, entity_ids, as_of=as_of, per_query=8, cap=cap * 3)
        items = {i.id: i for i in (await s.scalars(
            select(Item).where(Item.id.in_([c.item_id for c, _ in rows])))).all()} if rows else {}
        hits = []
        for c, src in rows:
            if exclude_item and c.item_id == exclude_item:
                continue
            it = items.get(c.item_id)
            hits.append(CorpusHit(c.id, c.text, c.quote, src.name, src.channel, src.tier, c.as_of, it.url if it else "",
                                  it.kind if it else "", c.status, is_primary(src, it, None)))
    hits.sort(key=lambda h: (not h.primary, -(h.as_of.toordinal())))
    return hits[:cap]


# --------------------------------------------------------------------------- web search
@dataclass
class WebResult:
    url: str
    title: str
    snippet: str = ""
    published: str | None = None


SEARCH_PROMPT = """Search the web for: {query}
{window}{domains}
Prefer primary sources: the company's own investor-relations pages and filings, regulators, official statistics,
the report or dataset a news story cites. Then reputable secondary reporting.
Answer with ONE JSON object only, listing at most {n} pages you actually found:
{{"results": [{{"url": "...", "title": "...", "snippet": "one sentence on what the page says", "published": "YYYY-MM-DD or null"}}]}}"""


async def _audit_tool(purpose: str, payload: dict, usd: float, out: dict | None, error: str | None = None) -> None:
    job_id, version = llm.job_ctx.get()
    try:
        async with session() as s:
            s.add(LLMCall(model=payload.get("model", ""), tier="tool", purpose=purpose, usd=usd, output=out, error=error,
                          input_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                          job_id=job_id, prompt_version=version))
            await s.commit()
    except Exception as exc:
        log.warning("tool audit write failed: %s", exc)


async def web_search(query: str, *, around: date | None = None, domain: str | None = None, n: int = 5,
                     client: httpx.AsyncClient | None = None) -> list[WebResult]:
    """One xAI Responses call with the web_search tool. Only URLs the tool actually cited are returned, so the
    model cannot hand us a page it made up. Cost goes on the verify ledger and into llm_calls."""
    s = settings()
    if await llm.spent_today(LEDGER) >= s.verify_daily_budget_usd:
        raise llm.BudgetExceeded("verify daily budget spent")
    window = (f"Focus on pages published between {around - timedelta(days=120)} and {around + timedelta(days=45)}.\n"
              if around else "")
    tool: dict = {"type": "web_search"}
    if domain:
        tool["allowed_domains"] = [domain]
    payload = {"model": s.model_bulk, "store": False, "max_tool_calls": 1, "tools": [tool],
               "input": [{"role": "user", "content": SEARCH_PROMPT.format(
                   query=query, window=window, n=n, domains=f"Search only {domain}.\n" if domain else "")}]}
    own = client is None
    client = client or httpx.AsyncClient(timeout=180)
    try:
        r = await client.post(XAI_URL, json=payload, headers={"Authorization": f"Bearer {s.xai_api_key}"})
        if r.status_code == 400 and domain:  # the domain filter is optional: fall back to naming it in the prompt
            tool.pop("allowed_domains", None)
            r = await client.post(XAI_URL, json=payload, headers={"Authorization": f"Bearer {s.xai_api_key}"})
        r.raise_for_status()
        data = r.json()
    except httpx.HTTPError as exc:
        await _audit_tool("web_search", payload, 0.0, None, error=str(exc)[:300])
        raise llm.LLMError(f"web_search: {exc}") from exc
    finally:
        if own:
            await client.aclose()
    usd = float((data.get("usage") or {}).get("cost_in_usd_ticks") or 0) / llm.TICKS_PER_USD
    await llm.book(f"{LEDGER}_search", usd)
    usage = data.get("usage") or {}
    llm.metered(usd, usage.get("input_tokens") or 0, usage.get("output_tokens") or 0)
    text, cited = "", set()
    for item in data.get("output", []) or []:
        for c in item.get("content", []) or []:
            if c.get("type") == "output_text":
                text += c.get("text", "")
                cited |= {a.get("url", "") for a in c.get("annotations", []) or [] if a.get("type") == "url_citation"}
    cited |= {c if isinstance(c, str) else c.get("url", "") for c in data.get("citations") or []}
    from rejo.harness.origin import canonical_url

    cited_c = {canonical_url(u) for u in cited if u}
    out: list[WebResult] = []
    m = re.search(r"\{.*\}", text, re.S)
    try:
        listed = json.loads(m.group(0)).get("results", []) if m else []
    except json.JSONDecodeError:
        listed = []
    for x in listed:
        u = (x or {}).get("url") or ""
        if u and canonical_url(u) in cited_c:
            out.append(WebResult(u, str(x.get("title") or "")[:200], str(x.get("snippet") or "")[:300], x.get("published")))
    listed_c = {canonical_url(w.url) for w in out}
    out += [WebResult(u, "") for u in cited if u and canonical_url(u) not in listed_c]
    await _audit_tool("web_search", payload, usd, {"query": query, "urls": [w.url for w in out][:n * 2]})
    return out[: n * 2]


# --------------------------------------------------------------------------- passages
@dataclass
class Passage:
    text: str
    offset: int
    page: int | None = None
    start_s: float | None = None
    end_s: float | None = None
    score: float = 0.0
    hits: list[str] = field(default_factory=list)


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(s: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(s) if len(n.replace(",", "").replace(".", "")) >= 2}


def find_passages(text: str, *, claim: str, quote: str = "", names: list[str] = (), k: int = MAX_PASSAGES) -> list[Passage]:
    """Windows of the document most likely to bear on the claim: where its quote, its numbers and its company
    names occur. Code only; the model then reads at most k windows."""
    from rejo.evidence.score import tokens

    if not text:
        return []
    want_num = _numbers(claim + " " + quote)
    want_tok = tokens(claim)
    names_l = [n.lower() for n in names if n and len(n) > 1]
    paras = [m for m in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]+)*", text)]
    cands: list[Passage] = []
    pages = [(m.start(), int(m.group(1))) for m in re.finditer(r"\f\[page (\d+)\]", text)]
    i = 0
    while i < len(paras):
        start = paras[i].start()
        end = paras[i].end()
        j = i + 1
        while j < len(paras) and paras[j].end() - start <= WINDOW:
            end = paras[j].end()
            j += 1
        w = text[start:min(end, start + WINDOW * 2)]
        wl = w.lower()
        hits = [n for n in names_l if n in wl]
        nums = want_num & _numbers(w)
        score = 3.0 * (quote and locate(quote, w) is not None) + 1.5 * len(nums) + 1.0 * len(hits) \
            + 0.15 * len(want_tok & tokens(w))
        if score > 0.5:
            page = next((p for off, p in reversed(pages) if off <= start), None)
            cands.append(Passage(w.strip(), start, page, score=score, hits=hits + sorted(nums)))
        i = j
    cands.sort(key=lambda p: -p.score)
    picked: list[Passage] = []
    for p in cands:
        if all(abs(p.offset - q.offset) > WINDOW for q in picked):
            picked.append(p)
        if len(picked) >= k:
            break
    return picked

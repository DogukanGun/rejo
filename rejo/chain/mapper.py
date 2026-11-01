"""Builds the dependency map. Two kinds of evidence, both kept with their source:
  1. DefiLlama protocol metadata: the oracles a protocol uses (primary / secondary / fallback).
  2. Docs pages: the model reads the page and names dependencies on known nodes, each with a verbatim sentence; an edge
     is kept only if that sentence is really on the page (so the model can't invent a link)."""

from __future__ import annotations

import logging
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.chain import market
from rejo.chain.universe import ORACLE_NAMES
from rejo.db import ChainEdge, ChainNode, session
from rejo.fetchers.base import html_to_text

log = logging.getLogger(__name__)
KINDS = ("oracle", "bridge", "collateral", "stake", "venue", "issuer", "built_on", "integrates")


class Dep(BaseModel):
    target: str = Field(description="id of a known node this protocol depends on")
    kind: Literal["oracle", "bridge", "collateral", "stake", "venue", "issuer", "built_on", "integrates"]
    quote: str = Field(description="one sentence copied verbatim from the page that states the dependency")


class Deps(BaseModel):
    deps: list[Dep] = Field(default_factory=list)


SYSTEM = """You map dependencies between Solana protocols and assets for an investment research tool.
From the page, list what the protocol `{node}` DEPENDS ON among the known nodes (never itself). Kinds:
oracle (prices come from it), bridge (assets arrive through it), collateral (accepts it as collateral), stake (stakes it),
venue (trades or routes through it), issuer (is issued by it), built_on (runs on it), integrates (other hard dependency).
Each item needs a sentence copied character for character from the page. If the page doesn't state it, leave it out.
Only current dependencies: skip anything the page calls deprecated, former, planned, unsupported or an example.
Known nodes (id: name): {known}"""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


async def oracle_edges() -> int:
    """Oracle edges from DefiLlama's oraclesBreakdown for every node with a protocol slug."""
    n = 0
    async with session() as s:
        nodes = (await s.scalars(select(ChainNode).where(ChainNode.llama_slug.isnot(None)))).all()
        for node in nodes:
            try:
                p = await market.protocol(node.llama_slug)
            except httpx.HTTPError as exc:
                log.info("defillama %s: %s", node.llama_slug, exc)
                continue
            for name, typ in p["oracles"]:
                dst = ORACLE_NAMES.get((name or "").lower().split()[0])
                if not dst or dst == node.id:
                    continue
                res = await s.execute(insert(ChainEdge).values(
                    src=node.id, dst=dst, kind="oracle", verified=True, source_url=p["source"],
                    quote=f"DefiLlama lists {name} as {(typ or 'an').lower()} oracle for {node.name}.").on_conflict_do_nothing())
                n += res.rowcount or 0
        await s.commit()
    return n


KEYWORDS = ("oracle", "collateral", "asset", "market", "bridge", "stake", "staking", "validator", "integrat", "partner", "risk",
            "liquidity", "lst", "price", "reserve", "vault", "token")


async def discover(url: str, limit: int = 4) -> list[str]:
    """The given page plus the most relevant pages from the site's llms.txt index (oracles, collateral, bridges...)."""
    from urllib.parse import urljoin, urlparse

    root = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    links: list[tuple[str, str]] = []
    for idx in (urljoin(url if url.endswith("/") else url + "/", "llms.txt"), f"{root}/llms.txt", f"{root}/docs/llms.txt"):
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
                r = await c.get(idx)
        except httpx.HTTPError:
            continue
        if r.status_code == 200 and "<html" not in r.text[:200].lower():
            links = re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)(?::\s*([^\n]*))?", r.text)
            links = [(f"{t} {d}".lower(), u) for t, u, d in links]
            if links:
                break
    scored = sorted(((sum(k in t for k in KEYWORDS), u) for t, u in links if urlparse(u).netloc == urlparse(url).netloc), reverse=True)
    picked = [u for n, u in scored if n > 0][:limit]
    return [url, *[u for u in picked if u != url]]


async def page_text(url: str) -> str:
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": "rejo-research/1 (+https://investrejo.com)"}) as c:
        r = await c.get(url)
    r.raise_for_status()
    return html_to_text(r.text)


async def doc_edges(node_id: str | None = None) -> dict:
    """Read each node's docs pages and keep the dependencies whose quote is verbatim on the page."""
    kept = dropped = 0
    async with session() as s:
        nodes = (await s.scalars(select(ChainNode))).all()
        known = {n.id: n.name for n in nodes}
        for node in nodes:
            if node_id and node.id != node_id:
                continue
            pages = [u for d in node.docs or [] for u in await discover(d)]
            for url in dict.fromkeys(pages):
                try:
                    full = await page_text(url)
                except httpx.HTTPError as exc:
                    log.info("docs %s: %s", url, exc)
                    continue
                page = _norm(full)
                found: list[Dep] = []
                for i in range(0, min(len(full), 90000), 30000):   # long pages in up to three windows
                    out = await llm.structured(
                        Deps, tier="bulk", effort="low", max_tokens=3000,
                        system=SYSTEM.format(node=node.id, known=", ".join(f"{k}: {v}" for k, v in known.items())),
                        user=llm.source_block(full[i:i + 30000], url=url, protocol=node.name))
                    found += out.deps
                for d in found:
                    if d.target not in known or d.target == node.id or len(d.quote) < 20 or _norm(d.quote) not in page:
                        dropped += 1
                        continue
                    res = await s.execute(insert(ChainEdge).values(src=node.id, dst=d.target, kind=d.kind, quote=d.quote[:600],
                                                                   source_url=url, verified=True).on_conflict_do_nothing())
                    kept += res.rowcount or 0
            await s.commit()
    return {"kept": kept, "dropped": dropped}


KAMINO_MAIN = "7u3HeHxYDLhnCoErrtycNokbQYbWGzLs6JSDqGAv5PfF"
KAMINO_API = f"https://api.kamino.finance/kamino-market/{KAMINO_MAIN}/reserves/metrics"


def _kind_for(symbol: str) -> str:
    u = symbol.upper()
    if u.endswith("SOL"):
        return "lst"
    if "USD" in u or u in ("CASH", "EURC", "PYUSD"):
        return "stablecoin"
    return "wrapped" if "BTC" in u or "ETH" in u else "token"


async def kamino_edges(min_usd: float = 5e6) -> int:
    """Collateral edges from Kamino's own market data: every reserve in the main market above min_usd, with its size.
    Assets not yet in the map are added as nodes (keyed by mint)."""
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(KAMINO_API)
    r.raise_for_status()
    n = 0
    async with session() as s:
        by_mint = {x.mint: x for x in (await s.scalars(select(ChainNode))).all() if x.mint}
        for res in r.json():
            usd, mint, sym = float(res.get("totalSupplyUsd") or 0), res.get("liquidityTokenMint"), res.get("liquidityToken") or "?"
            if usd < min_usd or not mint:
                continue
            node = by_mint.get(mint)
            if node is None:
                nid = re.sub(r"[^a-z0-9]", "", sym.lower())[:40] or mint[:12].lower()
                node = await s.get(ChainNode, nid) or ChainNode(id=nid, name=sym, kind=_kind_for(sym), symbol=sym, mint=mint,
                                                                 blurb="Listed in Kamino's main market")
                s.add(node)
                await s.flush()
                by_mint[mint] = node
            if node.id == "kamino":
                continue
            quote = f"Kamino's main market holds ${usd / 1e6:,.0f}m of {sym} (max LTV {float(res.get('maxLtv') or 0):.0%})."
            stmt = insert(ChainEdge).values(src="kamino", dst=node.id, kind="collateral", quote=quote, source_url=KAMINO_API,
                                            verified=True, exposure_usd=usd)
            await s.execute(stmt.on_conflict_do_update(index_elements=["src", "dst", "kind"],
                                                       set_={"quote": quote, "exposure_usd": usd, "source_url": KAMINO_API}))
            n += 1
        await s.commit()
    return n

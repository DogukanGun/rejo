"""The wider blockchain universe from DefiLlama: the largest chains, the largest DeFi protocols (grouped under their
parent, e.g. Aave V3 -> Aave) and the largest stablecoins. Idempotent; nodes already in the Solana seed are matched by
DefiLlama slug or symbol and only get the new fields. Protocols that keep a large share of TVL on one of the chains get
a sourced `built_on` edge to it."""

from __future__ import annotations

import logging
import re

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import ChainEdge, ChainNode, session

log = logging.getLogger(__name__)
LLAMA, STABLES = "https://api.llama.fi", "https://stablecoins.llama.fi"
SKIP_CATEGORIES = {"CEX", "Chain", "Bridge", "Canonical Bridge"}   # custodial / bridge escrow TVL is not a protocol's own
CHAIN_IDS = {"Solana": "sol", "Ethereum": "ethereum", "Bitcoin": "bitcoin", "BSC": "bsc", "Tron": "tron", "Base": "base",
             "Arbitrum": "arbitrum"}
KIND = {"Lending": "lending", "CDP": "lending", "Dexs": "dex", "DEX Aggregator": "dex", "Derivatives": "perps",
        "Liquid Staking": "staking", "Restaking": "staking", "Liquid Restaking": "staking", "Staking Pool": "staking",
        "Yield": "yield", "Yield Aggregator": "yield", "RWA": "rwa", "Basis Trading": "yield", "Oracle": "oracle",
        "Cross Chain Bridge": "bridge", "Onchain Capital Allocator": "yield", "Launchpad": "app"}


def nid(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())[:40] or "x"


def coin_for(gecko: str | None, address: str | None) -> str | None:
    if gecko:
        return f"coingecko:{gecko}"
    if address and address not in ("-", "null"):
        return address if ":" in address else f"ethereum:{address}"
    return None


async def _get(url: str):
    async with httpx.AsyncClient(timeout=90) as c:
        r = await c.get(url)
    r.raise_for_status()
    return r.json()


def group_protocols(protocols: list[dict], parents: list[dict], n: int) -> list[dict]:
    """Children summed under their parent; the n largest by TVL, custodial and bridge escrow left out."""
    pinfo = {p["id"]: p for p in parents}
    groups: dict[str, dict] = {}
    for p in protocols:
        if p.get("category") in SKIP_CATEGORIES or not p.get("tvl"):
            continue
        key = p.get("parentProtocol") or p["slug"]
        g = groups.setdefault(key, {"key": key, "tvl": 0.0, "children": [], "chain_tvl": {}})
        g["tvl"] += p["tvl"]
        g["children"].append(p)
        for ch, v in (p.get("chainTvls") or {}).items():
            if "-" not in ch and isinstance(v, (int, float)):
                g["chain_tvl"][ch] = g["chain_tvl"].get(ch, 0) + v
    out = []
    for g in sorted(groups.values(), key=lambda g: -g["tvl"])[:n]:
        top = max(g["children"], key=lambda p: p["tvl"])
        par = pinfo.get(g["key"], {})
        name = par.get("name") or (top["name"] if len(g["children"]) == 1 else re.sub(r"\s+V\d.*$", "", top["name"]))
        g.update(name=name, slug=g["key"].replace("parent#", ""), symbol=par.get("symbol") or top.get("symbol"),
                 category=top.get("category"), gecko=par.get("gecko_id") or top.get("gecko_id"),
                 address=par.get("address") or top.get("address"), url=par.get("url") or top.get("url"))
        out.append(g)
    return out


async def seed_top(n_protocols: int = 100, n_chains: int = 20, n_stables: int = 15) -> dict:
    protocols = await _get(f"{LLAMA}/protocols")
    try:
        parents = await _get(f"{LLAMA}/parentProtocols")
    except (httpx.HTTPError, ValueError):   # the endpoint has been seen returning non-JSON
        parents = []
    chains = sorted(await _get(f"{LLAMA}/v2/chains"), key=lambda c: -(c.get("tvl") or 0))[:n_chains]
    stables = sorted((await _get(f"{STABLES}/stablecoins?includePrices=false"))["peggedAssets"],
                     key=lambda x: -((x.get("circulating") or {}).get("peggedUSD") or 0))[:n_stables]
    added = updated = edges = 0
    async with session() as s:
        nodes = {x.id: x for x in (await s.scalars(select(ChainNode))).all()}
        by_slug = {x.llama_slug: x for x in nodes.values() if x.llama_slug}
        by_symbol = {(x.symbol or "").upper(): x for x in nodes.values() if x.kind == "stablecoin"}

        def upsert(node_id: str, existing: ChainNode | None, **f) -> ChainNode:
            nonlocal added, updated
            node = existing or nodes.get(node_id)
            if node is None:
                node = ChainNode(id=node_id, docs=[], **f)
                s.add(node)
                nodes[node_id] = node
                added += 1
            else:   # the hand-made Solana seed keeps its own name, kind and slug
                for k in ("chain", "coin_id", "category", "tvl"):
                    if f.get(k) is not None and (k == "tvl" or getattr(node, k) is None):
                        setattr(node, k, f[k])
                updated += 1
            return node

        chain_node: dict[str, ChainNode] = {}
        for c in chains:
            cid = CHAIN_IDS.get(c["name"], nid(c["name"]))
            chain_node[c["name"]] = upsert(cid, None, name=c["name"], kind="chain", symbol=c.get("tokenSymbol"), chain=c["name"].lower(),
                                           coin_id=coin_for(c.get("gecko_id"), None), category="Chain", tvl=c.get("tvl"),
                                           llama_slug=f"chain:{c['name']}", blurb=f"{c['name']} (layer 1 / layer 2)")
        for st in stables:
            supply = (st.get("circulating") or {}).get("peggedUSD")
            existing = by_symbol.get((st.get("symbol") or "").upper())
            upsert(existing.id if existing else nid(st["symbol"]), existing, name=st["name"], kind="stablecoin", symbol=st["symbol"],
                   chain="multi", coin_id=coin_for(st.get("gecko_id"), None), category="Stablecoin", tvl=supply,
                   llama_slug=f"stable:{st['id']}", blurb=f"{st['name']} stablecoin ({st.get('pegMechanism') or 'peg'})")
        for g in group_protocols(protocols, parents, n_protocols):
            existing = by_slug.get(g["slug"]) or next((by_slug[c["slug"]] for c in g["children"] if c["slug"] in by_slug), None)
            ch = max(g["chain_tvl"], key=g["chain_tvl"].get) if g["chain_tvl"] else None
            node = upsert(existing.id if existing else nid(g["name"]), existing, name=g["name"], kind=KIND.get(g["category"], "protocol"),
                          symbol=g["symbol"] if g["symbol"] not in (None, "-") else None, chain=(ch or "multi").lower(),
                          coin_id=coin_for(g["gecko"], g["address"]), category=g["category"], tvl=g["tvl"], llama_slug=g["slug"],
                          blurb=f"{g['category']} protocol")
            await s.flush()
            total = sum(g["chain_tvl"].values()) or 1
            for cname, v in g["chain_tvl"].items():
                tgt = chain_node.get(cname)
                if tgt is None or tgt.id == node.id or v / total < 0.15:
                    continue
                res = await s.execute(insert(ChainEdge).values(
                    src=node.id, dst=tgt.id, kind="built_on", verified=True, exposure_usd=v,
                    source_url=f"https://defillama.com/protocol/{g['slug']}",
                    quote=f"DefiLlama shows {node.name} with ${v / 1e9:,.2f}bn ({v / total:.0%}) of its TVL on {cname}.")
                    .on_conflict_do_update(index_elements=["src", "dst", "kind"], set_={"exposure_usd": v}))
                edges += res.rowcount or 0
        await s.commit()
    return {"added": added, "updated": updated, "built_on_edges": edges, "total": len(nodes)}

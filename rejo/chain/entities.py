"""Every map node is also a rejo entity (kind chain | protocol | token, industry "blockchain"), so theses, claims, kill
facts, beliefs and autothesis work on blockchain assets exactly as on companies. Tickers stay empty: crypto symbols
clash with stock tickers (W, RAY, OP), so prices route through the node's DefiLlama coin id instead. An entity the
news extractor already created for the same name ("Solana", "Aave") is adopted rather than duplicated."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import ChainNode, Entity, EntityAlias, session

INDUSTRY = "blockchain"
STAGE = {"chain": "Base layers", "oracle": "Infrastructure", "bridge": "Infrastructure", "staking": "Infrastructure",
         "lst": "Infrastructure", "dex": "DeFi", "lending": "DeFi", "perps": "DeFi", "yield": "DeFi", "protocol": "DeFi",
         "stablecoin": "Stablecoins & RWA", "rwa": "Stablecoins & RWA", "wrapped": "Stablecoins & RWA",
         "depin": "Apps", "meme": "Apps", "app": "Apps", "token": "Apps"}
# Symbols too ambiguous to be an alias on their own (common words, stock tickers, units).
STOP = {"W", "ONE", "OP", "RAY", "ORCA", "SKY", "ENA", "COMP", "GMX", "FLUID", "USD", "ETH2", "SAFE", "ID", "IT", "ON", "S",
        "IP", "ME", "AI", "HYPE", "BOB", "MORE", "SUN", "JUST", "PENDLE", "BTC", "SOL", "ETH"}
# Listed companies that bridge crypto to public markets: placed in the blockchain industry's last stage.
LISTED = {"COIN", "MSTR", "MARA", "RIOT", "CLSK", "HUT", "IREN", "BITF", "CORZ", "CRCL", "GLXY", "DFDV", "BMNR", "SBET"}
ENTITY_KINDS = ("chain", "protocol", "token")


def entity_kind(node: ChainNode) -> str:
    if node.kind == "chain":
        return "chain"
    return "token" if node.kind in ("stablecoin", "lst", "meme", "wrapped", "token") else "protocol"


def aliases(node: ChainNode) -> list[str]:
    from rejo.evidence.entities import normalise

    out = [node.name.lower(), normalise(node.name), node.id]
    if node.llama_slug and ":" not in node.llama_slug:
        out.append(node.llama_slug.lower())
    sym = (node.symbol or "").lstrip("$")
    if len(sym) >= 3 and sym.upper() not in STOP:
        out.append(sym.lower())
    return list(dict.fromkeys(a for a in out if len(a) >= 3))


async def sync() -> dict:
    """Create / update one entity per node, its aliases, and the blockchain industry on listed crypto companies."""
    created = adopted = updated = 0
    async with session() as s:
        alias = dict((await s.execute(select(EntityAlias.alias, EntityAlias.entity_id))).all())
        for node in (await s.scalars(select(ChainNode))).all():
            e = await s.get(Entity, node.entity_id) if node.entity_id else None
            if e is None:
                cand = alias.get(node.name.lower())
                e = await s.get(Entity, cand) if cand else None
                if e is not None and (e.ticker or e.kind in ("person", "place")):
                    e = None   # a listed company or a person with that name: never hijack it
                if e is not None:
                    adopted += 1
                else:
                    e = Entity(kind=entity_kind(node), name=node.name)
                    s.add(e)
                    created += 1
                await s.flush()
                node.entity_id = e.id
            else:
                updated += 1
            e.kind, e.industry, e.stage, e.in_universe = entity_kind(node), INDUSTRY, STAGE.get(node.kind, "DeFi"), True
            e.sector = "Digital Assets"
            e.meta = {**(e.meta or {}), "chain_node": node.id, "coin_id": node.coin_id, "llama_slug": node.llama_slug,
                      "chain": node.chain, "category": node.category, "summary": node.blurb}
            for a in aliases(node):
                if alias.get(a) in (None, e.id):
                    await s.execute(insert(EntityAlias).values(alias=a, entity_id=e.id, rule="chain").on_conflict_do_nothing())
                    alias[a] = e.id
        listed = (await s.scalars(select(Entity).where(Entity.ticker.in_(LISTED)))).all()
        for e in listed:
            e.industry, e.stage = INDUSTRY, "On/off-ramps & treasuries"
        await s.commit()
    return {"created": created, "adopted": adopted, "updated": updated, "listed": len(listed)}

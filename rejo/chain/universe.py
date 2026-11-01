"""The seed universe: Solana assets and protocols worth mapping. Mints and Aurora asset ids are resolved live (Aurora's
token list is the authority on what can be traded); definitional edges (a token's issuer, an LST's stake) carry the
issuer's own site as source; every other edge comes from DefiLlama metadata or a verbatim quote on a docs page."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import ChainEdge, ChainNode, session

LLAMA = "https://defillama.com/protocol/"

# id, name, kind, symbol, mint, decimals, llama_slug, docs, blurb
NODES = [
    ("sol", "Solana", "chain", "SOL", "So11111111111111111111111111111111111111112", 9, None, [], "The base layer"),
    ("usdc", "USDC (Circle)", "stablecoin", "USDC", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", 6, None, ["https://www.circle.com/usdc"], "Circle's dollar stablecoin"),
    ("usdt", "USDT (Tether)", "stablecoin", "USDT", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", 6, None, [], "Tether's dollar stablecoin"),
    ("pyth", "Pyth Network", "oracle", "PYTH", "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3", 6, "pyth-network", ["https://docs.pyth.network/price-feeds"], "Price oracle"),
    ("switchboard", "Switchboard", "oracle", None, None, None, None, [], "Price oracle"),
    ("chainlink", "Chainlink", "oracle", None, None, None, None, [], "Price oracle"),
    ("chaos", "Chaos Labs (Edge)", "oracle", None, None, None, None, [], "Risk and price oracle"),
    ("wormhole", "Wormhole", "bridge", "W", "85VBFQZC9TZkfaptBWjvUw7YbZjy52A6mjtPGjstQAmQ", 6, "wormhole", ["https://wormhole.com/docs/"], "Cross-chain messaging and token bridge"),
    ("jito", "Jito", "staking", "JTO", "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", 9, "jito-liquid-staking", [], "MEV-aware liquid staking; JTO governs it"),
    ("jitosol", "JitoSOL", "lst", "JitoSOL", "J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn", 9, None, [], "Jito's liquid staking token"),
    ("marinade", "Marinade", "staking", "MNDE", "MNDEFzGvMt87ueuHvVU9VcTqsAP5b3fTGPsHuuPA5ey", 9, "marinade-liquid-staking", ["https://docs.marinade.finance/"], "Liquid staking"),
    ("msol", "mSOL", "lst", "mSOL", "mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So", 9, None, [], "Marinade's liquid staking token"),
    ("sanctum", "Sanctum", "staking", "CLOUD", None, None, "sanctum", ["https://learn.sanctum.so/docs"], "LST infrastructure and router"),
    ("jupiter", "Jupiter", "dex", "JUP", "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", 6, "jupiter", ["https://dev.jup.ag/docs"], "Swap aggregator, perps, LST"),
    ("jupperps", "Jupiter Perpetuals", "perps", None, None, None, "jupiter-perpetual-exchange", ["https://station.jup.ag/guides/perpetual-exchange/how-it-works"], "Perpetuals exchange (JLP pool)"),
    ("kamino", "Kamino", "lending", "KMNO", "KMNo3nJsBXfcpJTVhZcXLW7RmTwTt4GVFE7suUBo9sS", 6, "kamino-lend", ["https://docs.kamino.finance/products/borrow-lend"], "Lending and liquidity vaults"),
    ("marginfi", "marginfi", "lending", None, None, None, "marginfi", ["https://docs.marginfi.com/"], "Lending"),
    ("drift", "Drift", "perps", "DRIFT", "DriFtupJYLTosbwoN8koMbEYSx54aFAVLddWsbksjwg7", 6, "drift-trade", ["https://docs.drift.trade/protocol/about-v3/oracles"], "Perps, spot and lending"),
    ("raydium", "Raydium", "dex", "RAY", "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", 6, "raydium-amm", [], "AMM and launchpad"),
    ("orca", "Orca", "dex", "ORCA", "orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE", 6, "orca-dex", ["https://docs.orca.so/"], "Concentrated-liquidity DEX"),
    ("helium", "Helium", "depin", "HNT", "hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux", 8, None, ["https://docs.helium.com/"], "Decentralised wireless network"),
    ("render", "Render", "depin", "RENDER", "rndrizKT3MK1iimdxRdWabcF7Zg7AR5T4nud4EkHBof", 8, None, [], "GPU rendering network"),
    ("bonk", "Bonk", "meme", "Bonk", "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", 5, None, [], "Memecoin"),
    ("wif", "dogwifhat", "meme", "$WIF", "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm", 6, None, [], "Memecoin"),
    ("xbtc", "xBTC", "wrapped", "xBTC", "CtzPWv73Sn1dMGVU3ZtLv9yWSyUAanBni19YWDaznnkn", 8, None, [], "Bitcoin on Solana"),
]

# Definitional edges: (src, dst, kind, statement, source url). src depends on dst.
DEFINED = [
    ("jitosol", "jito", "issuer", "JitoSOL is the liquid staking token issued by the Jito stake pool.", "https://www.jito.network/"),
    ("jitosol", "sol", "stake", "JitoSOL represents staked SOL.", "https://www.jito.network/"),
    ("msol", "marinade", "issuer", "mSOL is the liquid staking token issued by Marinade.", "https://marinade.finance/"),
    ("msol", "sol", "stake", "mSOL represents staked SOL.", "https://marinade.finance/"),
    ("jito", "sol", "built_on", "Jito runs on Solana.", "https://www.jito.network/"),
    ("marinade", "sol", "built_on", "Marinade runs on Solana.", "https://marinade.finance/"),
    ("sanctum", "sol", "built_on", "Sanctum runs on Solana.", "https://www.sanctum.so/"),
    ("jupiter", "sol", "built_on", "Jupiter runs on Solana.", "https://jup.ag/"),
    ("jupperps", "jupiter", "issuer", "Jupiter Perpetuals is part of Jupiter.", "https://jup.ag/"),
    ("kamino", "sol", "built_on", "Kamino runs on Solana.", "https://kamino.com/"),
    ("marginfi", "sol", "built_on", "marginfi runs on Solana.", "https://www.marginfi.com/"),
    ("drift", "sol", "built_on", "Drift runs on Solana.", "https://www.drift.trade/"),
    ("raydium", "sol", "built_on", "Raydium runs on Solana.", "https://raydium.io/"),
    ("orca", "sol", "built_on", "Orca runs on Solana.", "https://www.orca.so/"),
    ("helium", "sol", "built_on", "Helium moved its network to Solana.", "https://docs.helium.com/"),
    ("render", "sol", "built_on", "RENDER is an SPL token on Solana.", "https://rendernetwork.com/"),
    ("bonk", "sol", "built_on", "Bonk is an SPL token on Solana.", "https://bonkcoin.com/"),
    ("wif", "sol", "built_on", "dogwifhat is an SPL token on Solana.", "https://dogwifcoin.org/"),
    ("usdc", "sol", "built_on", "USDC is issued natively on Solana by Circle.", "https://www.circle.com/usdc"),
]
MULTI = {"usdc", "usdt", "pyth", "switchboard", "chainlink", "chaos", "wormhole"}   # not Solana-only
ORACLE_NAMES = {"pyth": "pyth", "switchboard": "switchboard", "chainlink": "chainlink", "chaos": "chaos"}


async def seed() -> dict:
    """Upsert the nodes and definitional edges (idempotent)."""
    async with session() as s:
        for nid, name, kind, sym, mint, dec, slug, docs, blurb in NODES:
            chain = "multi" if nid in MULTI else "solana"
            await s.execute(insert(ChainNode).values(id=nid, name=name, kind=kind, symbol=sym, mint=mint, decimals=dec,
                                                     llama_slug=slug, docs=docs, blurb=blurb, chain=chain)
                            .on_conflict_do_update(index_elements=["id"], set_=dict(name=name, kind=kind, symbol=sym, mint=mint,
                                                   decimals=dec, llama_slug=slug, docs=docs, blurb=blurb, chain=chain)))
        for src, dst, kind, quote, url in DEFINED:
            await s.execute(insert(ChainEdge).values(src=src, dst=dst, kind=kind, quote=quote, source_url=url, verified=False)
                            .on_conflict_do_nothing())
        await s.commit()
        return {"nodes": len(NODES), "edges": len(DEFINED)}


async def resolve_aurora(tokens: list[dict]) -> int:
    """Mark nodes Aurora can trade on Solana (matched by mint; SOL by its native asset)."""
    by_mint = {t.get("contractAddress"): t for t in tokens if t.get("blockchain") == "sol" and t.get("contractAddress")}
    native = next((t for t in tokens if t.get("blockchain") == "sol" and not t.get("contractAddress")), None)
    n = 0
    async with session() as s:
        for node in (await s.scalars(select(ChainNode))).all():
            t = native if node.id == "sol" else by_mint.get(node.mint)
            asset = t["assetId"] if t else None
            if node.aurora_asset != asset:
                node.aurora_asset = asset
            n += bool(asset)
        await s.commit()
    return n

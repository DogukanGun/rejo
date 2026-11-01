"""Real logos for blockchain assets, fetched server-side into rejo's logo cache (data/logos/entity/<entity id>), so the
browser keeps loading them from /logo/entity/<id> like every company logo. Sources, in order: Jupiter's token list
(Solana tokens), DefiLlama's icon CDN (chains, protocols, stablecoins by CoinGecko id), and CoinGecko's coin image as
a last resort (slow, rate-limited, so only for what is still missing)."""

from __future__ import annotations

import asyncio
import logging

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import ChainNode, session
from rejo.universe.logos import _get, _save, path_for

log = logging.getLogger(__name__)
ICONS = "https://icons.llamao.fi/icons"
JUP = "https://lite-api.jup.ag/tokens/v2/search?query="
GECKO = "https://api.coingecko.com/api/v3/coins/{}?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false"


async def fetch(c: httpx.AsyncClient, u: str) -> tuple[bytes, str] | None:
    """rejo's image check; DefiLlama's own resized icons may be tiny (Base's is a ~200-byte square) and are trusted."""
    if got := await _get(c, u):
        return got
    if u.startswith(ICONS):
        try:
            r = await c.get(u, timeout=12)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/") and len(r.content) >= 100:
                return r.content, r.headers["content-type"]
        except Exception:
            return None
    return None


def ipfs(u: str) -> str:
    return u.replace("https://ipfs.io/ipfs/", "https://dweb.link/ipfs/")


async def jupiter_icons(c: httpx.AsyncClient, mints: list[str]) -> dict[str, str]:
    """mint -> icon URL, in batches (one request per 50 mints keeps under the rate limit)."""
    out: dict[str, str] = {}
    for i in range(0, len(mints), 50):
        try:
            r = await c.get(JUP + ",".join(mints[i:i + 50]), timeout=20)
            out |= {t["id"]: ipfs(t["icon"]) for t in r.json() if t.get("icon")}
        except Exception as exc:   # a missing icon falls back to the next source, never an error
            log.info("jupiter icons: %s", exc)
    return out


def candidates(n: ChainNode, jup: dict[str, str]) -> list[str]:
    q = "?w=96&h=96"
    gecko = n.coin_id[10:] if (n.coin_id or "").startswith("coingecko:") else None
    out: list[str] = []
    if n.mint and n.mint in jup:
        out.append(jup[n.mint])
    if n.kind == "chain":
        out += [f"{ICONS}/chains/rsz_{n.name.lower()}{q}", f"{ICONS}/chains/rsz_{n.name.lower()}"]
    if n.kind == "stablecoin" and gecko:
        out.append(f"{ICONS}/pegged/{gecko}{q}")
    if n.llama_slug and ":" not in n.llama_slug:
        out.append(f"{ICONS}/protocols/{n.llama_slug}{q}")
    out.append(f"{ICONS}/protocols/{n.id}{q}")
    return out


async def gecko_image(c: httpx.AsyncClient, gecko: str) -> str | None:
    try:
        r = await c.get(GECKO.format(gecko), timeout=20)
        return ((r.json() or {}).get("image") or {}).get("large") if r.status_code == 200 else None
    except Exception:
        return None


async def fetch_all(force: bool = False, concurrency: int = 6) -> dict:
    async with session() as s:
        nodes = (await s.scalars(select(ChainNode).where(ChainNode.entity_id.isnot(None)))).all()
    todo = [n for n in nodes if force or not path_for("entity", str(n.entity_id)).exists()]
    stats = {"total": len(nodes), "ok": 0, "cached": len(nodes) - len(todo), "missing": []}
    headers = {"User-Agent": settings().user_agent, "Accept": "image/avif,image/webp,image/png,image/*,*/*;q=0.8"}
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(headers=headers, follow_redirects=True, timeout=15) as c:
        jup = await jupiter_icons(c, [n.mint for n in todo if n.mint])
        left: list[ChainNode] = []

        async def one(n: ChainNode) -> None:
            async with sem:
                for u in candidates(n, jup):
                    if got := await fetch(c, u):
                        _save(path_for("entity", str(n.entity_id)), got)
                        stats["ok"] += 1
                        return
            left.append(n)

        await asyncio.gather(*(one(n) for n in todo))
        for n in left:   # CoinGecko last, one at a time (free tier rate limit)
            got = None
            if (n.coin_id or "").startswith("coingecko:") and (img := await gecko_image(c, n.coin_id[10:])):
                got = await _get(c, img)
                await asyncio.sleep(2.5)
            if got:
                _save(path_for("entity", str(n.entity_id)), got)
                stats["ok"] += 1
            else:
                stats["missing"].append(n.name)
    return stats

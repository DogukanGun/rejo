"""Public market data for the map and the rules: prices and history (DefiLlama coins), protocol TVL and fees
(DefiLlama). Free, no keys; every number carries the URL it came from."""

from __future__ import annotations

import statistics
import time
from datetime import UTC, date, datetime

import httpx

COINS = "https://coins.llama.fi"
LLAMA = "https://api.llama.fi"
_cache: dict[str, tuple[float, object]] = {}


async def _get(url: str, ttl: int = 300):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(url)
    r.raise_for_status()
    data = r.json()
    _cache[url] = (time.time(), data)
    return data


def coin_id(mint: str | None, node_id: str, coin: str | None = None) -> str | None:
    if coin:
        return coin
    if node_id == "sol":
        return "coingecko:solana"
    return f"solana:{mint}" if mint else None


def node_coin(node) -> str | None:
    return coin_id(node.mint, node.id, getattr(node, "coin_id", None))


async def prices(coins: list[str]) -> dict[str, float]:
    if not coins:
        return {}
    d = await _get(f"{COINS}/prices/current/{','.join(coins)}", ttl=60)
    return {k: v["price"] for k, v in (d.get("coins") or {}).items()}


async def history(coin: str, days: int = 30) -> list[tuple[int, float]]:
    d = await _get(f"{COINS}/chart/{coin}?span={days}&period=1d", ttl=1800)
    pts = ((d.get("coins") or {}).get(coin) or {}).get("prices") or []
    return [(p["timestamp"], p["price"]) for p in pts]


def _week(series: list[tuple[int, float]]) -> float | None:
    if not series:
        return None
    return next((v for t, v in reversed(series) if t <= series[-1][0] - 7 * 86400), None)


async def protocol(slug: str) -> dict:
    """TVL (or stablecoin supply) now and 7 days ago, and the oracles DefiLlama lists. Slugs: a protocol slug,
    `chain:<Name>` for a chain's TVL, `stable:<id>` for a stablecoin's circulating supply."""
    if slug.startswith("chain:"):
        name = slug[6:]
        pts = [(p["date"], p["tvl"]) for p in await _get(f"{LLAMA}/v2/historicalChainTvl/{name}", ttl=1800)]
        return {"tvl": pts[-1][1] if pts else None, "tvl_7d_ago": _week(pts), "oracles": [],
                "source": f"https://defillama.com/chain/{name}"}
    if slug.startswith("stable:"):
        sid = slug[7:]
        rows = await _get(f"https://stablecoins.llama.fi/stablecoincharts/all?stablecoin={sid}", ttl=1800)
        pts = [(int(p["date"]), (p.get("totalCirculatingUSD") or {}).get("peggedUSD") or 0) for p in rows]
        return {"tvl": pts[-1][1] if pts else None, "tvl_7d_ago": _week(pts), "oracles": [], "supply": True,
                "source": f"https://defillama.com/stablecoin/{sid}"}
    d = await _get(f"{LLAMA}/protocol/{slug}", ttl=1800)
    tvl = d.get("tvl") or []
    now_ = tvl[-1]["totalLiquidityUSD"] if tvl else None
    week = next((p["totalLiquidityUSD"] for p in reversed(tvl) if p["date"] <= (tvl[-1]["date"] - 7 * 86400)), None) if tvl else None
    return {"tvl": now_, "tvl_7d_ago": week, "oracles": [(o.get("name"), o.get("type")) for o in d.get("oraclesBreakdown") or []],
            "source": f"https://defillama.com/protocol/{slug}"}


async def fees_7d(slug: str) -> float | None:
    try:
        d = await _get(f"{LLAMA}/summary/fees/{slug}?dataType=dailyFees", ttl=3600)
    except httpx.HTTPError:
        return None
    return d.get("total7d")


async def metric(name: str, node, ) -> tuple[float | None, str]:
    """One number for a kill fact or rule: price, price_change_7d (%), vs_avg_20d (%), tvl, tvl_change_7d (%), fees_7d.
    For a stablecoin, tvl is its circulating supply."""
    cid = node_coin(node)
    if name in ("price", "price_change_7d", "vs_avg_20d"):
        if not cid:
            return None, ""
        src = f"{COINS}/chart/{cid}"
        h = await history(cid, 30)
        if not h:
            return None, src
        last = h[-1][1]
        if name == "price":
            return last, src
        if name == "price_change_7d":
            return (last / h[-8][1] - 1) * 100 if len(h) >= 8 else None, src
        avg = statistics.fmean(p for _, p in h[-20:])
        return (last / avg - 1) * 100, src
    if not node.llama_slug:
        return None, ""
    if name == "fees_7d":
        if ":" in node.llama_slug:
            return None, ""
        return await fees_7d(node.llama_slug), f"https://defillama.com/protocol/{node.llama_slug}"
    p = await protocol(node.llama_slug)
    if name == "tvl":
        return p["tvl"], p["source"]
    if name == "tvl_change_7d":
        return ((p["tvl"] / p["tvl_7d_ago"] - 1) * 100 if p["tvl"] and p["tvl_7d_ago"] else None), p["source"]
    return None, ""


async def coin_change(coin: str, since: date) -> tuple[float | None, float | None, float | None]:
    """(last price, change since a date, 30-day change) as fractions; (None, None, None) when there is no history."""
    try:
        pts = await history(coin, 365)
    except Exception:   # price colour on a page, never a reason to fail it
        return None, None, None
    if len(pts) < 2:
        return (pts[-1][1] if pts else None), None, None
    ts = datetime.combine(since, datetime.min.time(), tzinfo=UTC).timestamp()
    base = next((p for t, p in pts if t >= ts), None)
    last = pts[-1][1]
    return last, (last / base - 1 if base else None), (last / pts[-31][1] - 1 if len(pts) > 31 else None)

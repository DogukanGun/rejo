"""Aurora Intents (1Click Swap API) client: supported tokens, dry and live quotes, deposit submission and status.
Docs: https://docs.intents.aurora.dev/api-reference/swap-api-reference. The key is public by design but kept in config."""

from __future__ import annotations

import time

import httpx

from rejo.config import settings

FINAL = {"SUCCESS", "REFUNDED", "FAILED"}
_tokens: tuple[float, list[dict]] = (0.0, [])


class AuroraError(RuntimeError):
    pass


def _key() -> str:
    k = settings().aurora_api_key
    if not k:
        raise AuroraError("Aurora isn't set up yet: add AURORA_API_KEY (studio.aurora.dev).")
    return k


async def _req(method: str, path: str, **kw) -> dict:
    async with httpx.AsyncClient(base_url=settings().aurora_base_url, timeout=45) as c:
        r = await c.request(method, path, **kw)
    try:
        body = r.json()
    except ValueError:
        body = {"message": r.text[:300]}
    if r.status_code >= 300:
        raise AuroraError(f"Aurora {r.status_code}: {body.get('message') or body}")
    return body


async def tokens(force: bool = False) -> list[dict]:
    """Every token Aurora can route (cached 10 minutes). The list is public, so a placeholder key works without setup."""
    global _tokens
    if not force and _tokens[1] and time.time() - _tokens[0] < 600:
        return _tokens[1]
    body = await _req("GET", f"/api/tokens/{settings().aurora_api_key or 'public'}")
    _tokens = (time.time(), body.get("tokens", []))
    return _tokens[1]


def quote_body(*, origin: str, destination: str, amount: str, wallet: str, dry: bool, confidential: bool = False,
               slippage_bps: int | None = None, refund_to: str | None = None) -> dict:
    """An EXACT_INPUT swap paid from the user's own wallet on the origin chain, delivered to `wallet` on the destination
    chain; refunds go back to the origin wallet. confidential=True uses Aurora Confidential Intents ("advanced"): the
    origin wallet and routing path go through a private NEAR shard; only the destination settlement is public."""
    return {"dry": dry, "swapType": "EXACT_INPUT", "depositType": "ORIGIN_CHAIN", "depositMode": "SIMPLE",
            "amount": str(amount), "originAsset": origin, "destinationAsset": destination,
            "slippageTolerance": slippage_bps if slippage_bps is not None else settings().chain_slippage_bps,
            "refundTo": refund_to or wallet, "refundType": "ORIGIN_CHAIN",
            "recipient": wallet, "recipientType": "DESTINATION_CHAIN", "quoteWaitingTimeMs": 3000,
            "confidentiality": "advanced" if confidential else "public", "sessionId": "rejo"}


async def quote(**kw) -> dict:
    return await _req("POST", f"/api/quote/{_key()}", json=quote_body(**kw))


async def submit_deposit(tx_hash: str, deposit_address: str) -> dict:
    return await _req("POST", f"/api/deposit/submit/{_key()}", json={"txHash": tx_hash, "depositAddress": deposit_address})


async def status(deposit_address: str) -> dict:
    return await _req("GET", f"/api/status/{_key()}", params={"depositAddress": deposit_address})

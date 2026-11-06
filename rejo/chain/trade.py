"""Intents: proposed (with a dry quote) -> approved (live quote, deposit address) -> deposited (the user's wallet signed
and sent) -> SUCCESS / REFUNDED / FAILED, as Aurora reports. Hard limits hold at proposal and again at approval: the
kill switch, a per-trade cap and a per-user daily cap.

A buy can be paid from another chain (USDC on Base, ETH on Arbitrum, BTC...): Aurora takes the deposit there and
delivers the asset to the user's Solana wallet; refunds go back to the user's address on the paying chain. Every step
is written to the intent's timeline (with timestamps, intent hashes and explorer links) so the lifecycle can be shown."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.chain import aurora, market
from rejo.config import settings
from rejo.db import ChainIntent, ChainNode

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
OPEN = ("proposed", "awaiting_deposit", "KNOWN_DEPOSIT_TX", "PENDING_DEPOSIT", "INCOMPLETE_DEPOSIT", "PROCESSING")
COUNTED = ("awaiting_deposit", "KNOWN_DEPOSIT_TX", "PENDING_DEPOSIT", "INCOMPLETE_DEPOSIT", "PROCESSING", "SUCCESS")
# What a buy can be paid with: (Aurora chain, symbol, how the user pays, EVM chain id)
PAY_WITH = [
    ("sol", "USDC", "solana", None), ("sol", "USDT", "solana", None), ("sol", "SOL", "solana", None),
    ("base", "USDC", "evm", "0x2105"), ("base", "ETH", "evm", "0x2105"),
    ("arb", "USDC", "evm", "0xa4b1"), ("arb", "ETH", "evm", "0xa4b1"),
    ("eth", "USDC", "evm", "0x1"), ("eth", "USDT", "evm", "0x1"), ("eth", "ETH", "evm", "0x1"),
    ("op", "USDC", "evm", "0xa"), ("pol", "USDC", "evm", "0x89"), ("bsc", "USDT", "evm", "0x38"),
    ("btc", "BTC", "address", None), ("tron", "USDT", "address", None),
]
CHAIN_NAME = {"sol": "Solana", "base": "Base", "arb": "Arbitrum", "eth": "Ethereum", "op": "Optimism", "pol": "Polygon",
              "bsc": "BNB Chain", "btc": "Bitcoin", "tron": "Tron"}
STEP = {"KNOWN_DEPOSIT_TX": "Deposit seen on the paying chain", "PENDING_DEPOSIT": "Waiting for the deposit",
        "INCOMPLETE_DEPOSIT": "Deposit below the quoted amount", "PROCESSING": "Solvers filling the intent",
        "SUCCESS": "Delivered to the Solana wallet", "REFUNDED": "Refunded to the paying address", "FAILED": "Failed"}


class TradeError(ValueError):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def mark(it: ChainIntent, step: str, note: str = "", **extra) -> None:
    """Append one lifecycle step (a new list, so the JSONB change is saved)."""
    it.timeline = [*(it.timeline or []), {"at": now().isoformat(), "step": step, "note": note, **extra}]


async def usdc(s: AsyncSession) -> ChainNode:
    n = await s.get(ChainNode, "usdc")
    if not n or not n.aurora_asset:
        raise TradeError("USDC isn't resolved against Aurora yet: run the map refresh.")
    return n


async def pay_options() -> list[dict]:
    """The ways to pay for a buy, resolved against Aurora's live token list (with prices)."""
    toks = {(t["blockchain"], t["symbol"]): t for t in await aurora.tokens()}
    out = []
    for chain, sym, how, chain_id in PAY_WITH:
        t = toks.get((chain, sym))
        if t:
            out.append({"asset": t["assetId"], "chain": chain, "chain_name": CHAIN_NAME.get(chain, chain), "symbol": sym, "how": how,
                        "chain_id": chain_id, "contract": t.get("contractAddress"), "decimals": t["decimals"], "price": t.get("price")})
    return out


async def spent_today(s: AsyncSession, user_id: int) -> float:
    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return float(await s.scalar(select(func.coalesce(func.sum(ChainIntent.amount_usd), 0)).where(
        ChainIntent.user_id == user_id, ChainIntent.created_at >= day, ChainIntent.status.in_(COUNTED))) or 0)


async def check_limits(s: AsyncSession, user_id: int, amount_usd: float) -> None:
    st = settings()
    if not st.chain_trading_enabled:
        raise TradeError("Trading is switched off (kill switch).")
    if amount_usd <= 0:
        raise TradeError("Amount must be above zero.")
    if amount_usd > st.chain_max_trade_usd:
        raise TradeError(f"Above the per-trade limit of ${st.chain_max_trade_usd:,.0f}.")
    if await spent_today(s, user_id) + amount_usd > st.chain_max_day_usd:
        raise TradeError(f"Above the daily limit of ${st.chain_max_day_usd:,.0f}.")


async def legs(s: AsyncSession, node: ChainNode, side: str, amount_usd: float, pay_with: str | None = None) -> dict:
    """Origin and destination of the swap, the origin amount in smallest units, and how the user pays."""
    if not node.aurora_asset:
        raise TradeError(f"{node.name} can't be traded through Aurora Intents.")
    if node.id == "usdc" and not pay_with:
        raise TradeError("Pick an asset other than USDC.")
    cash = await usdc(s)
    if side == "buy":
        if pay_with and pay_with != cash.aurora_asset:
            opt = next((o for o in await pay_options() if o["asset"] == pay_with), None)
            if opt is None:
                raise TradeError("That payment option isn't available.")
            if not opt["price"]:
                raise TradeError(f"No price for {opt['symbol']} on {opt['chain_name']}.")
            if pay_with == node.aurora_asset:
                raise TradeError("Paying with the asset you are buying.")
            return {"origin": pay_with, "destination": node.aurora_asset, "amount": int(amount_usd / opt["price"] * 10 ** opt["decimals"]),
                    "chain": opt["chain"], "symbol": opt["symbol"], "contract": opt["contract"], "decimals": opt["decimals"]}
        return {"origin": cash.aurora_asset, "destination": node.aurora_asset, "amount": int(round(amount_usd * 10 ** 6)),
                "chain": "sol", "symbol": "USDC", "contract": USDC_MINT, "decimals": 6}
    cid = market.node_coin(node)
    price = (await market.prices([cid])).get(cid) if cid else None
    if not price:
        raise TradeError(f"No price for {node.name}.")
    return {"origin": node.aurora_asset, "destination": cash.aurora_asset, "amount": int(amount_usd / price * 10 ** (node.decimals or 0)),
            "chain": "sol", "symbol": node.symbol, "contract": None if node.id == "sol" else node.mint, "decimals": node.decimals}


def _quote_kw(it: ChainIntent, wallet: str, dry: bool, confidential: bool | None = None) -> dict:
    return {"origin": it.origin_asset, "destination": it.destination_asset, "amount": it.amount, "wallet": wallet, "dry": dry,
            "confidential": it.confidential if confidential is None else confidential,
            "refund_to": it.refund_to if it.origin_chain != "sol" else None, "slippage_bps": it.slippage_bps}


async def propose(s: AsyncSession, *, user_id: int, node: ChainNode, side: str, amount_usd: float, wallet: str | None,
                  reason: str = "", strategy_id: int | None = None, confidential: bool = False, pay_with: str | None = None,
                  refund_to: str | None = None, refund_test: bool = False) -> ChainIntent:
    """refund_test: a real intent with 0.01% slippage, which a moving market can't fill, so Aurora refunds the deposit
    to the paying address: the honest way to show the failure path end to end."""
    if side not in ("buy", "sell"):
        raise TradeError("side must be buy or sell")
    await check_limits(s, user_id, amount_usd)
    lg = await legs(s, node, side, amount_usd, pay_with if side == "buy" else None)
    it = ChainIntent(user_id=user_id, strategy_id=strategy_id, side=side, origin_asset=lg["origin"], destination_asset=lg["destination"],
                     amount=str(lg["amount"]), amount_usd=round(amount_usd, 2), reason=reason[:1000], wallet=wallet,
                     confidential=confidential, status="proposed", origin_chain=lg["chain"], origin_symbol=lg["symbol"],
                     origin_contract=lg["contract"], origin_decimals=lg["decimals"], refund_to=refund_to, timeline=[],
                     slippage_bps=1 if refund_test else None)
    mark(it, "Proposed", reason[:200], pay=f"{lg['symbol']} on {CHAIN_NAME.get(lg['chain'], lg['chain'])}",
         mode="Refund test: 0.01% slippage, expected to be refunded" if refund_test else None)
    if wallet and settings().aurora_api_key and (it.origin_chain == "sol" or refund_to):
        try:
            it.preview = await aurora.quote(**_quote_kw(it, wallet, dry=True))
            q = it.preview.get("quote") or {}
            mark(it, "Preview quote (dry run, nothing moves)", f"{q.get('amountInFormatted')} {lg['symbol']} → ~{q.get('amountOutFormatted')}",
                 seconds=q.get("timeEstimate"))
        except aurora.AuroraError as exc:
            it.error = str(exc)[:500]
    s.add(it)
    await s.flush()
    return it


async def compare(it_like: ChainIntent, wallet: str) -> dict:
    """The same intent quoted public and confidential (dry runs): what privacy costs."""
    pub = (await aurora.quote(**_quote_kw(it_like, wallet, dry=True, confidential=False))).get("quote") or {}
    conf = (await aurora.quote(**_quote_kw(it_like, wallet, dry=True, confidential=True))).get("quote") or {}

    def side(q):
        return {k: q.get(k) for k in ("amountInFormatted", "amountOutFormatted", "amountOutUsd", "minAmountOut", "timeEstimate")}

    a, b = float(pub.get("amountOutUsd") or 0), float(conf.get("amountOutUsd") or 0)
    return {"public": side(pub), "confidential": side(conf), "cost_usd": round(a - b, 4),
            "cost_bps": round((a - b) / a * 1e4, 1) if a else None}


async def approve(s: AsyncSession, it: ChainIntent, wallet: str, refund_to: str | None = None) -> ChainIntent:
    """The user said yes: a live quote, so Aurora assigns the deposit address the wallet will pay into."""
    if it.status != "proposed":
        raise TradeError(f"This intent is {it.status}, not awaiting approval.")
    await check_limits(s, it.user_id, it.amount_usd)
    it.wallet = wallet
    if refund_to:
        it.refund_to = refund_to
    if it.origin_chain != "sol" and not it.refund_to:
        raise TradeError(f"Give your {CHAIN_NAME.get(it.origin_chain, it.origin_chain)} address for refunds.")
    q = await aurora.quote(**_quote_kw(it, wallet, dry=False))
    qq = q.get("quote") or {}
    addr = qq.get("depositAddress")
    if not addr:
        raise TradeError("Aurora returned no deposit address; try again.")
    it.quote, it.deposit_address, it.status, it.error, it.updated_at = q, addr, "awaiting_deposit", None, now()
    mark(it, "Approved: live quote on mainnet", f"Pay {qq.get('amountInFormatted')} {it.origin_symbol} to {addr[:6]}…{addr[-4:]}; "
         f"receive ~{qq.get('amountOutFormatted')}", deadline=qq.get("deadline"), seconds=qq.get("timeEstimate"),
         correlation=q.get("correlationId"))
    return it


def _sync(it: ChainIntent, r: dict) -> None:
    status = r.get("status") or it.status
    if r.get("swapDetails"):
        it.swap = r["swapDetails"]
    if status != it.status and status in STEP:
        sw = it.swap or {}
        extra = {}
        if status == "SUCCESS":
            extra = {"out": sw.get("amountOutFormatted"), "out_usd": sw.get("amountOutUsd"),
                     "intents": sw.get("intentHashes") or [], "near_txs": sw.get("nearTxHashes") or [],
                     "destination_txs": sw.get("destinationChainTxHashes") or []}
        elif status in ("PROCESSING", "KNOWN_DEPOSIT_TX"):
            extra = {"origin_txs": sw.get("originChainTxHashes") or []}
        elif status in ("REFUNDED", "FAILED"):
            extra = {"reason": sw.get("refundReason") or ("The swap could not be filled within its limits" if status == "REFUNDED" else None),
                     "refunded": sw.get("refundedAmountFormatted"), "refunded_usd": sw.get("refundedAmountUsd"), "to": it.refund_to or it.wallet,
                     "origin_txs": sw.get("originChainTxHashes") or []}
        elif status == "INCOMPLETE_DEPOSIT":
            extra = {"deposited": sw.get("depositedAmountFormatted"), "needed": ((it.quote or {}).get("quote") or {}).get("amountInFormatted")}
        mark(it, STEP[status], **extra)
    it.status, it.updated_at = status, now()


async def deposited(it: ChainIntent, tx_hash: str) -> ChainIntent:
    if not it.deposit_address:
        raise TradeError("Approve the intent first.")
    it.deposit_tx = tx_hash
    mark(it, f"Deposit sent from {CHAIN_NAME.get(it.origin_chain, it.origin_chain)}", tx=tx_hash)
    try:
        _sync(it, await aurora.submit_deposit(tx_hash, it.deposit_address))
    except aurora.AuroraError as exc:   # the status poll still picks the deposit up
        it.error = str(exc)[:500]
        it.status = "KNOWN_DEPOSIT_TX"
    it.updated_at = now()
    return it


async def refresh(it: ChainIntent) -> ChainIntent:
    if not it.deposit_address or it.status in aurora.FINAL or it.status in ("proposed", "cancelled"):
        return it
    _sync(it, await aurora.status(it.deposit_address))
    return it


EXPLORER = {"sol": "https://solscan.io/tx/{}", "eth": "https://etherscan.io/tx/{}", "base": "https://basescan.org/tx/{}",
            "arb": "https://arbiscan.io/tx/{}", "op": "https://optimistic.etherscan.io/tx/{}", "pol": "https://polygonscan.com/tx/{}",
            "bsc": "https://bscscan.com/tx/{}", "btc": "https://mempool.space/tx/{}", "tron": "https://tronscan.org/#/transaction/{}"}


def view(it: ChainIntent, nodes: dict[str, ChainNode]) -> dict:
    by_asset = {n.aurora_asset: n for n in nodes.values() if n.aurora_asset}
    o, d = by_asset.get(it.origin_asset), by_asset.get(it.destination_asset)
    q = (it.quote or it.preview or {}).get("quote") or {}
    sw = it.swap or {}
    how = next((h for c, sym, h, _ in PAY_WITH if c == it.origin_chain and sym == it.origin_symbol), "solana")
    chain_id = next((cid for c, sym, _, cid in PAY_WITH if c == it.origin_chain and sym == it.origin_symbol), None)
    return {"id": it.id, "strategy_id": it.strategy_id, "side": it.side, "status": it.status, "reason": it.reason,
            "origin": it.origin_symbol or (o.symbol if o else it.origin_asset), "destination": d.symbol if d else it.destination_asset,
            "origin_node": o.id if o else None, "origin_chain": it.origin_chain, "origin_chain_name": CHAIN_NAME.get(it.origin_chain, it.origin_chain),
            "pay_how": how, "chain_id": chain_id, "origin_contract": it.origin_contract, "origin_decimals": it.origin_decimals,
            "refund_to": it.refund_to, "amount": it.amount, "amount_usd": it.amount_usd, "confidential": it.confidential,
            "wallet": it.wallet, "deposit_address": it.deposit_address, "deposit_tx": it.deposit_tx, "error": it.error,
            "deposit_explorer": EXPLORER.get(it.origin_chain, "").format(it.deposit_tx) if it.deposit_tx else None,
            "quote": {k: q.get(k) for k in ("amountInFormatted", "amountOutFormatted", "amountOutUsd", "minAmountOut", "timeEstimate", "deadline")},
            "fills": {"in": sw.get("amountInFormatted"), "out": sw.get("amountOutFormatted"), "out_usd": sw.get("amountOutUsd"),
                      "origin_txs": sw.get("originChainTxHashes") or [], "destination_txs": sw.get("destinationChainTxHashes") or [],
                      "intents": sw.get("intentHashes") or [], "near_txs": sw.get("nearTxHashes") or [],
                      "refund_reason": sw.get("refundReason")},
            "refund": {"amount": sw.get("refundedAmountFormatted"), "usd": sw.get("refundedAmountUsd"), "reason": sw.get("refundReason"),
                       "to": it.refund_to or it.wallet, "deposited": sw.get("depositedAmountFormatted")},
            "live": it.status not in ("proposed", "cancelled"), "refund_test": it.slippage_bps == 1,
            "timeline": it.timeline or [], "created_at": it.created_at, "updated_at": it.updated_at}

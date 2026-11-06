"""Chain API: the map and read-across, strategies, and intents (propose -> approve -> sign in wallet -> track)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth import uid
from rejo.auth.routes import admin_only
from rejo.chain import aurora, market, readacross, rules, trade, universe, wallet
from rejo.config import settings
from rejo.db import ChainEdge, ChainIntent, ChainNode, ChainStrategy, User, get_session

log = logging.getLogger(__name__)
router = APIRouter(prefix="/chain", tags=["chain"])
_refreshing: dict = {}


async def _nodes(s: AsyncSession) -> dict[str, ChainNode]:
    return {n.id: n for n in (await s.scalars(select(ChainNode))).all()}


def _node(n: ChainNode, price: float | None = None) -> dict:
    return {"id": n.id, "name": n.name, "kind": n.kind, "symbol": n.symbol, "mint": n.mint, "tradable": bool(n.aurora_asset),
            "llama_slug": n.llama_slug, "blurb": n.blurb, "price": price, "chain": n.chain, "category": n.category, "tvl": n.tvl,
            "entity_id": n.entity_id}


def _edge(e: ChainEdge) -> dict:
    return {"id": e.id, "src": e.src, "dst": e.dst, "kind": e.kind, "quote": e.quote, "source_url": e.source_url, "verified": e.verified,
            "exposure_usd": e.exposure_usd}


@router.get("/config")
async def config(s: AsyncSession = Depends(get_session)):
    st = settings()
    return {"aurora_ready": bool(st.aurora_api_key), "trading_enabled": st.chain_trading_enabled,
            "max_trade_usd": st.chain_max_trade_usd, "max_day_usd": st.chain_max_day_usd,
            "spent_today_usd": await trade.spent_today(s, uid()), "slippage_bps": st.chain_slippage_bps,
            "rules": rules.RULES, "metrics": rules.METRICS, "events": readacross.EVENTS, "refresh": _refreshing}


@router.get("/map")
async def chain_map(s: AsyncSession = Depends(get_session)):
    nodes = await _nodes(s)
    ids = {n.id: market.node_coin(n) for n in nodes.values()}
    try:
        px = await market.prices([c for c in ids.values() if c])
    except Exception as exc:   # prices are decoration on the map, never a reason to fail it
        log.info("prices: %s", exc)
        px = {}
    edges = (await s.scalars(select(ChainEdge).order_by(ChainEdge.id))).all()
    return {"nodes": [_node(n, px.get(ids[n.id])) for n in nodes.values()], "edges": [_edge(e) for e in edges]}


@router.get("/nodes/{nid}")
async def node_detail(nid: str, s: AsyncSession = Depends(get_session)):
    n = await s.get(ChainNode, nid)
    if not n:
        raise HTTPException(404)
    metrics = {}
    for m in rules.METRICS:
        try:
            v, src = await market.metric(m, n)
        except Exception:
            v, src = None, ""
        if v is not None and not (m in ("tvl", "fees_7d") and not v):
            metrics[m] = {"value": v, "source": src}
    deps = (await s.scalars(select(ChainEdge).where(ChainEdge.src == nid))).all()
    users = (await s.scalars(select(ChainEdge).where(ChainEdge.dst == nid))).all()
    return {"node": _node(n, (metrics.get("price") or {}).get("value")), "metrics": metrics,
            "depends_on": [_edge(e) for e in deps], "depended_on_by": [_edge(e) for e in users]}


@router.get("/readacross/{nid}")
async def read_across(nid: str, depth: int = 2):
    try:
        return {"node": nid, "reached": await readacross.reach(nid, depth=min(max(depth, 1), 3))}
    except KeyError:
        raise HTTPException(404) from None


async def _refresh(docs: bool) -> None:
    from rejo.chain import mapper

    _refreshing.update(running=True, error=None)
    try:
        from rejo.chain import entities, top

        out = {"seed": await universe.seed()}
        out["top"] = await top.seed_top()
        out["tradable"] = await universe.resolve_aurora(await aurora.tokens(force=True))
        out["entities"] = await entities.sync()
        from rejo.chain import logos

        out["logos"] = {k: v for k, v in (await logos.fetch_all()).items() if k != "missing"}
        from rejo.chain import sources

        try:
            out["news_sources"] = await sources.ensure()
        except Exception as exc:   # feeds are a bonus on top of the map; never fail the refresh on them
            out["news_sources"] = f"error: {exc}"[:200]
        out["oracle_edges"] = await mapper.oracle_edges()
        out["kamino_edges"] = await mapper.kamino_edges()
        if docs:
            out["doc_edges"] = await mapper.doc_edges()
        _refreshing.update(last=out)
    except Exception as exc:
        log.exception("chain refresh")
        _refreshing.update(error=str(exc)[:300])
    finally:
        _refreshing["running"] = False


@router.post("/refresh")
async def refresh_map(docs: bool = True, _: User = Depends(admin_only)):
    """Seed nodes, resolve tradable assets against Aurora, and (re)build sourced edges. Runs in the background."""
    if _refreshing.get("running"):
        return {"started": False, "running": True}
    asyncio.get_running_loop().create_task(_refresh(docs))
    return {"started": True}


# ------------------------------------------------------------------ strategies
class KillFact(BaseModel):
    metric: str
    node: str | None = None
    op: str = Field(pattern="^[<>]$")
    value: float
    label: str = ""


class StrategyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    node_id: str
    rule: str
    params: dict = {}
    kill_facts: list[KillFact] = []
    thesis: str = ""
    thesis_id: int | None = None
    wallet: str | None = None
    confidential: bool = False
    active: bool = True


def _strategy(st: ChainStrategy) -> dict:
    return {c: getattr(st, c) for c in ("id", "name", "node_id", "rule", "params", "kill_facts", "thesis", "thesis_id", "wallet",
                                        "confidential", "active", "last_eval_at", "last_check", "created_at")}


async def _own_strategy(s: AsyncSession, sid: int) -> ChainStrategy:
    st = await s.get(ChainStrategy, sid)
    if not st or st.user_id != uid():
        raise HTTPException(404)
    return st


def _validate(body: StrategyIn, nodes: dict) -> None:
    if body.rule not in rules.RULES:
        raise HTTPException(422, f"rule must be one of {list(rules.RULES)}")
    if body.node_id not in nodes or not nodes[body.node_id].aurora_asset:
        raise HTTPException(422, "Pick an asset Aurora can trade.")
    for k in body.kill_facts:
        if k.metric not in rules.METRICS or (k.node and k.node not in nodes):
            raise HTTPException(422, f"Unknown kill-fact metric or node: {k.metric} / {k.node}")
    amt = float(body.params.get("amount_usd") or 10)
    if amt > settings().chain_max_trade_usd:
        raise HTTPException(422, f"amount_usd is above the per-trade limit of ${settings().chain_max_trade_usd:,.0f}")


async def _check_thesis(s: AsyncSession, body: StrategyIn) -> None:
    if body.thesis_id is not None:
        from rejo.thesis.access import get_visible

        await get_visible(s, body.thesis_id)


@router.get("/strategies")
async def strategies(s: AsyncSession = Depends(get_session)):
    rows = (await s.scalars(select(ChainStrategy).where(ChainStrategy.user_id == uid()).order_by(ChainStrategy.id.desc()))).all()
    return [_strategy(r) for r in rows]


@router.post("/strategies", status_code=201)
async def new_strategy(body: StrategyIn, s: AsyncSession = Depends(get_session)):
    _validate(body, await _nodes(s))
    await _check_thesis(s, body)
    st = ChainStrategy(user_id=uid(), **body.model_dump(exclude={"kill_facts"}), kill_facts=[k.model_dump() for k in body.kill_facts])
    s.add(st)
    await s.commit()
    return _strategy(st)


@router.put("/strategies/{sid}")
async def edit_strategy(sid: int, body: StrategyIn, s: AsyncSession = Depends(get_session)):
    st = await _own_strategy(s, sid)
    _validate(body, await _nodes(s))
    await _check_thesis(s, body)
    for k, v in body.model_dump(exclude={"kill_facts"}).items():
        setattr(st, k, v)
    st.kill_facts = [k.model_dump() for k in body.kill_facts]
    await s.commit()
    return _strategy(st)


@router.delete("/strategies/{sid}")
async def delete_strategy(sid: int, s: AsyncSession = Depends(get_session)):
    await s.delete(await _own_strategy(s, sid))
    await s.commit()
    return {"ok": True}


@router.post("/strategies/{sid}/evaluate")
async def evaluate_strategy(sid: int, s: AsyncSession = Depends(get_session)):
    st = await _own_strategy(s, sid)
    d, it = await rules.evaluate(s, st)
    await s.commit()
    return {"decision": d, "intent": trade.view(it, await _nodes(s)) if it else None}


# ------------------------------------------------------------------ intents
class IntentIn(BaseModel):
    node_id: str
    side: str
    amount_usd: float = Field(gt=0)
    wallet: str | None = None
    reason: str = ""
    confidential: bool = False
    pay_with: str | None = None            # Aurora asset id to pay a buy with (any chain); default USDC on Solana
    refund_to: str | None = Field(default=None, max_length=120)   # the user's address on the paying chain
    refund_test: bool = False              # 0.01% slippage: a real intent the market can't fill, refunded to the payer


class WalletIn(BaseModel):
    wallet: str = Field(min_length=32, max_length=64)
    refund_to: str | None = Field(default=None, max_length=120)


class TxIn(BaseModel):
    tx: str = Field(min_length=40, max_length=120)


async def _own_intent(s: AsyncSession, iid: int) -> ChainIntent:
    it = await s.get(ChainIntent, iid)
    if not it or it.user_id != uid():
        raise HTTPException(404)
    return it


def _fail(exc: Exception):
    raise HTTPException(409 if isinstance(exc, trade.TradeError) else 502, str(exc)) from exc


@router.get("/intents")
async def intents(s: AsyncSession = Depends(get_session)):
    nodes = await _nodes(s)
    rows = (await s.scalars(select(ChainIntent).where(ChainIntent.user_id == uid()).order_by(ChainIntent.id.desc()).limit(200))).all()
    return [trade.view(r, nodes) for r in rows]


@router.post("/intents", status_code=201)
async def new_intent(body: IntentIn, s: AsyncSession = Depends(get_session)):
    node = await s.get(ChainNode, body.node_id)
    if not node:
        raise HTTPException(404)
    try:
        it = await trade.propose(s, user_id=uid(), node=node, side=body.side, amount_usd=body.amount_usd, wallet=body.wallet,
                                 reason=body.reason or ("Refund test" if body.refund_test else "Manual"), confidential=body.confidential,
                                 pay_with=body.pay_with, refund_to=body.refund_to, refund_test=body.refund_test)
    except (trade.TradeError, aurora.AuroraError) as exc:
        _fail(exc)
    await s.commit()
    return trade.view(it, await _nodes(s))


@router.post("/intents/{iid}/approve")
async def approve_intent(iid: int, body: WalletIn, s: AsyncSession = Depends(get_session)):
    it = await _own_intent(s, iid)
    try:
        await trade.approve(s, it, body.wallet, body.refund_to)
    except (trade.TradeError, aurora.AuroraError) as exc:
        _fail(exc)
    await s.commit()
    return trade.view(it, await _nodes(s))


@router.get("/intents/{iid}/tx")
async def intent_tx(iid: int, s: AsyncSession = Depends(get_session)):
    """The unsigned deposit transaction for the user's wallet to sign (base58)."""
    it = await _own_intent(s, iid)
    if it.status != "awaiting_deposit" or not it.deposit_address or not it.wallet:
        raise HTTPException(409, "Approve the intent first.")
    if it.origin_chain != "sol":
        raise HTTPException(409, "This intent is paid on another chain: sign it in that chain's wallet.")
    try:
        tx = await wallet.deposit_tx(payer=it.wallet, deposit_address=it.deposit_address, amount=int(it.amount),
                                     mint=it.origin_contract, decimals=it.origin_decimals)
    except wallet.WalletError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"tx": tx, "deposit_address": it.deposit_address, "amount": it.amount, "symbol": it.origin_symbol}


@router.get("/intents/{iid}/qr.svg")
async def intent_qr(iid: int, s: AsyncSession = Depends(get_session)):
    """QR code of the deposit (with the amount, for Bitcoin) for paying from a wallet rejo doesn't drive."""
    import io

    import segno
    from fastapi.responses import Response

    it = await _own_intent(s, iid)
    if not it.deposit_address:
        raise HTTPException(409, "Approve the intent first.")
    amt = int(it.amount) / 10 ** (it.origin_decimals or 0)
    payload = f"bitcoin:{it.deposit_address}?amount={amt:.8f}" if it.origin_chain == "btc" else it.deposit_address
    buf = io.BytesIO()
    segno.make(payload, error="m").save(buf, kind="svg", scale=5, border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml")


@router.get("/pay-options")
async def pay_options():
    try:
        return await trade.pay_options()
    except aurora.AuroraError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/compare")
async def compare_quotes(body: IntentIn, s: AsyncSession = Depends(get_session)):
    """Dry-run the same intent public and confidential, side by side (nothing is saved, nothing moves)."""
    node = await s.get(ChainNode, body.node_id)
    if not node:
        raise HTTPException(404)
    if not body.wallet:
        raise HTTPException(422, "Connect a Solana wallet first.")
    try:
        lg = await trade.legs(s, node, body.side, body.amount_usd, body.pay_with if body.side == "buy" else None)
        if lg["chain"] != "sol" and not body.refund_to:
            raise trade.TradeError(f"Give your {trade.CHAIN_NAME.get(lg['chain'], lg['chain'])} address for refunds.")
        probe = ChainIntent(origin_asset=lg["origin"], destination_asset=lg["destination"], amount=str(lg["amount"]),
                            origin_chain=lg["chain"], refund_to=body.refund_to, confidential=False)
        return await trade.compare(probe, body.wallet) | {"pay": f"{lg['symbol']} on {trade.CHAIN_NAME.get(lg['chain'], lg['chain'])}"}
    except (trade.TradeError, aurora.AuroraError) as exc:
        _fail(exc)


@router.post("/intents/{iid}/deposit")
async def intent_deposit(iid: int, body: TxIn, s: AsyncSession = Depends(get_session)):
    it = await _own_intent(s, iid)
    try:
        await trade.deposited(it, body.tx)
    except trade.TradeError as exc:
        _fail(exc)
    await s.commit()
    return trade.view(it, await _nodes(s))


@router.post("/intents/{iid}/refresh")
async def intent_refresh(iid: int, s: AsyncSession = Depends(get_session)):
    it = await _own_intent(s, iid)
    try:
        await trade.refresh(it)
    except aurora.AuroraError as exc:
        _fail(exc)
    await s.commit()
    return trade.view(it, await _nodes(s))


@router.post("/intents/{iid}/cancel")
async def intent_cancel(iid: int, s: AsyncSession = Depends(get_session)):
    it = await _own_intent(s, iid)
    if it.status not in ("proposed", "awaiting_deposit"):
        raise HTTPException(409, f"Can't cancel an intent that is {it.status}.")
    it.status, it.updated_at = "cancelled", trade.now()
    await s.commit()
    return trade.view(it, await _nodes(s))


# ------------------------------------------------------------------ theses and published readings
_publishing: dict = {}


@router.post("/publish")
async def publish_metrics(_: User = Depends(admin_only)):
    """Publish today's on-chain readings as claims and run them past every kill fact (also runs every 6 hours)."""
    from rejo.chain import publish

    if _publishing.get("running"):
        return {"started": False, "running": True}

    async def go():
        _publishing.update(running=True, error=None)
        try:
            from rejo.chain import logos

            _publishing["logos"] = {k: v for k, v in (await logos.fetch_all()).items() if k != "missing"}
            _publishing["last"] = await publish.run()
        except Exception as exc:
            log.exception("chain publish")
            _publishing["error"] = str(exc)[:300]
        finally:
            _publishing["running"] = False

    asyncio.get_running_loop().create_task(go())
    return {"started": True}


class ThesisIn(BaseModel):
    node_id: str | None = None
    question: str | None = Field(default=None, max_length=600)


def default_question(n: ChainNode) -> str:
    what = {"chain": "chain", "stablecoin": "stablecoin"}.get(n.kind, n.category or "protocol")
    return (f"What is the 6-month investment case for {n.name} ({what}): will its TVL, fees and price hold up against "
            f"its competitors, and what in its dependencies (oracles, bridges, collateral, chains) could break it?")


@router.post("/theses")
async def chain_thesis(body: ThesisIn, s: AsyncSession = Depends(get_session)):
    """Write a thesis on a blockchain asset with rejo's normal thesis builder (a background job; poll /jobs/{id})."""
    import uuid

    from rejo.api.app import JOBS
    from rejo.auth import can_write
    from rejo.thesis import build as thesis_build

    node = await s.get(ChainNode, body.node_id) if body.node_id else None
    if body.node_id and node is None:
        raise HTTPException(404)
    question = (body.question or "").strip() or (default_question(node) if node else "")
    if not question:
        raise HTTPException(422, "Give a node or a question.")
    me, private = uid(), not can_write()
    job = uuid.uuid4().hex[:12]
    JOBS[job] = {"status": "running", "question": question, "user_id": me}

    async def go():
        try:
            t = await thesis_build.build(question, user_id=me, private=private,
                                         origin={"chain_node": node.id} if node else {"chain": True})
            JOBS[job] = {"status": "done", "thesis_id": t.id}
        except Exception as exc:
            JOBS[job] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    asyncio.get_running_loop().create_task(go())
    return {"job": job, "question": question}


async def _thesis_asset(s: AsyncSession, tid: int, fs) -> str | None:
    """What to trade on a thesis: a tradable asset it is about; else SOL when it is about Solana's ecosystem."""
    from sqlalchemy import text

    ids = {e for f in fs for e in (f.entity_ids or [])} | {e for (row,) in (await s.execute(
        text("SELECT entity_ids FROM pillars WHERE thesis_id = :t"), {"t": tid})).all() for e in (row or [])}
    if not ids:
        return None
    nodes = (await s.scalars(select(ChainNode).where(ChainNode.entity_id.in_(ids)))).all()
    tradable = [n.id for n in nodes if n.aurora_asset and n.kind != "stablecoin"]
    if tradable:
        return tradable[0]
    return "sol" if any(n.chain == "solana" for n in nodes) else None


@router.get("/theses")
async def chain_theses(s: AsyncSession = Depends(get_session)):
    """Live theses on blockchain assets (by their kill facts, pillars or origin), with kill-fact status."""
    from sqlalchemy import text

    from rejo.db import Falsifier, Thesis, ThesisEvent
    from rejo.thesis.access import visible

    ids = [r for (r,) in (await s.execute(text("""
        SELECT DISTINCT x.thesis_id FROM (
          SELECT thesis_id, unnest(entity_ids) e FROM falsifiers UNION ALL SELECT thesis_id, unnest(entity_ids) e FROM pillars) x
        JOIN entities en ON en.id = x.e WHERE en.industry = 'blockchain'
        UNION SELECT id FROM theses WHERE body->'origin' ? 'chain_node' OR body->'origin' ? 'chain'"""))).all()]
    if not ids:
        return []
    rows = (await s.scalars(select(Thesis).where(Thesis.id.in_(ids), Thesis.superseded_by.is_(None), visible())
                            .order_by(Thesis.created_at.desc()))).all()
    out = []
    for t in rows:
        fs = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == t.id))).all()
        open_ev = await s.scalar(select(func.count()).select_from(ThesisEvent).where(
            ThesisEvent.thesis_id == t.id, ThesisEvent.reviewed.is_(False), ThesisEvent.kind == "kill_risk"))
        out.append({"id": t.id, "title": t.title, "claim": t.claim, "status": t.status, "p": t.p, "confidence": t.confidence,
                    "asset": await _thesis_asset(s, t.id, fs),
                    "created_at": t.created_at, "open_kill_events": open_ev or 0,
                    "origin": ((t.body or {}).get("origin") or {}).get("chain_node"),
                    "kill_facts": [{"description": f.description, "metric": f.metric, "comparator": f.comparator,
                                    "threshold": f.threshold, "status": f.status} for f in fs]})
    return out


# ------------------------------------------------------------------ a connection on the map, and demo theses
async def _metrics(n: ChainNode) -> dict:
    out = {}
    for m in ("tvl", "tvl_change_7d", "fees_7d", "price", "price_change_7d"):
        try:
            v, src = await market.metric(m, n)
        except Exception:   # a missing series just leaves the cell empty
            v, src = None, ""
        if v is not None and not (m in ("tvl", "fees_7d") and not v):
            out[m] = {"value": v, "source": src}
    return out


@router.get("/edges/{eid}")
async def edge_detail(eid: int, s: AsyncSession = Depends(get_session)):
    """One connection: who depends on whom and how, the evidence, the money at stake, both ends' live numbers, and how
    strongly trouble at the dependency reaches the dependent."""
    e = await s.get(ChainEdge, eid)
    if not e:
        raise HTTPException(404)
    src, dst = await s.get(ChainNode, e.src), await s.get(ChainNode, e.dst)
    others = (await s.scalars(select(ChainEdge).where(
        ((ChainEdge.src == e.src) & (ChainEdge.dst == e.dst)) | ((ChainEdge.src == e.dst) & (ChainEdge.dst == e.src)),
        ChainEdge.id != e.id))).all()
    ms, md = await asyncio.gather(_metrics(src), _metrics(dst))
    share, base = None, (md.get("tvl") or {}).get("value")
    if base is None and dst.kind == "lst":   # an LST's supply is its issuer's staking TVL
        iss = await s.scalar(select(ChainEdge).where(ChainEdge.src == dst.id, ChainEdge.kind == "issuer"))
        if iss and (n := await s.get(ChainNode, iss.dst)):
            v, src_url = await market.metric("tvl", n)
            if v:
                base = v
                md["supply"] = {"value": v, "source": src_url, "via": n.name}
    if e.exposure_usd and base:
        share = e.exposure_usd / base   # how much of the dependency's TVL / supply sits here
    meaning = {
        "oracle": f"{src.name} reads prices from {dst.name}: a stale or wrong {dst.name} price misprices {src.name}'s positions and liquidations.",
        "collateral": f"{src.name} accepts {dst.name} as collateral: a {dst.name} depeg or exploit hits {src.name}'s loans and liquidations.",
        "built_on": f"{src.name} runs on {dst.name}: an outage, congestion or fee spike on {dst.name} stops or slows {src.name}.",
        "stake": f"{src.name} is staked {dst.name}: its value follows {dst.name} and the stake pool's validators.",
        "issuer": f"{src.name} is issued by {dst.name}: a failure at {dst.name} puts {src.name}'s backing at risk.",
        "bridge": f"{src.name} moves assets through {dst.name}: a bridge exploit can leave them unbacked.",
        "venue": f"{src.name} trades mostly through {dst.name}: liquidity there sets its price.",
    }.get(e.kind, f"{src.name} depends on {dst.name} ({e.kind}).")
    return {"edge": _edge(e), "src": _node(src), "dst": _node(dst), "src_metrics": ms, "dst_metrics": md,
            "weight": readacross.WEIGHT.get(e.kind, 0.5), "share_of_dst": share, "meaning": meaning,
            "also": [_edge(x) for x in others],
            "question": f"How exposed is {src.name} to {dst.name} through its {e.kind.replace('_', ' ')} dependency, and what "
                        f"would a failure or shock at {dst.name} do to {src.name}'s TVL, fees and token price over the next 3 months?"}


DEMO_QUESTIONS = [
    "Will Lido keep its share of staked ETH over the next 6 months as EigenLayer restaking and other liquid staking protocols grow?",
    "Is Aave losing its lead in DeFi lending to Morpho and Spark over the next 3 months, measured by TVL and fees?",
    "Will JitoSOL keep growing as Kamino's largest liquid-staking collateral on Solana, and what breaks for Kamino if Jito's TVL falls?",
    "Will USDC gain share of stablecoin supply against USDT over the next 6 months?",
    "How exposed are Solana DeFi protocols (Kamino, Drift, Jupiter Perpetuals) to a failure of the Pyth oracle?",
]


@router.post("/theses/demo")
async def demo_theses(_: User = Depends(admin_only)):
    """Write the demo set of blockchain theses one after another in the background (each like a normal thesis job)."""
    import uuid

    from rejo.api.app import JOBS
    from rejo.thesis import build as thesis_build

    me = uid()
    jobs = []
    for q in DEMO_QUESTIONS:
        jid = uuid.uuid4().hex[:12]
        JOBS[jid] = {"status": "queued", "question": q, "user_id": me}
        jobs.append((jid, q))

    async def go():
        for jid, q in jobs:
            JOBS[jid]["status"] = "running"
            try:
                t = await thesis_build.build(q, user_id=me, origin={"chain": True, "demo": True})
                JOBS[jid] = {"status": "done", "thesis_id": t.id}
            except Exception as exc:
                JOBS[jid] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    asyncio.get_running_loop().create_task(go())
    return {"jobs": [{"job": j, "question": q} for j, q in jobs]}

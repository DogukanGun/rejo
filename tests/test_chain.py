"""Chain: the map only keeps edges whose quote is on the page; read-across follows dependents with sources; strategies
propose (never execute) and respect kill facts; intents hold the kill switch, per-trade and daily limits, belong to their
user, and go proposed -> approved (deposit address) -> signed deposit -> SUCCESS."""

import base58
import pytest
from solders.transaction import Transaction

from rejo import llm
from rejo.chain import aurora, mapper, market, readacross, rules, universe, wallet
from rejo.config import settings
from rejo.db import ChainEdge, ChainIntent, ChainStrategy, session
from tests.test_orgs import auth_on, login, world  # noqa: F401  (auth_on is an autouse fixture)

USDC_ID = "nep141:sol-usdc"
SOL_ID = "nep141:sol.omft.near"
WALLET = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
DEPOSIT = "4Nd1mBQtrMJVYVfKf2PJy9NZUZdTAsp7D4xWLs4gDB4T"
QUOTES: list[dict] = []
PRICES = {"coingecko:solana": 100.0}
HISTORY: dict[str, list] = {}
PROTOCOLS: dict[str, dict] = {}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    QUOTES.clear()
    HISTORY.clear()
    monkeypatch.setattr(settings(), "aurora_api_key", "k")
    monkeypatch.setattr(settings(), "chain_trading_enabled", True)
    monkeypatch.setattr(settings(), "chain_max_trade_usd", 25.0)
    monkeypatch.setattr(settings(), "chain_max_day_usd", 40.0)

    async def quote(**kw):
        QUOTES.append(kw)
        q = {"amountInFormatted": "10", "amountOutFormatted": "0.1"}
        return {"quote": q if kw["dry"] else q | {"depositAddress": DEPOSIT}, "quoteRequest": aurora.quote_body(**kw)}

    async def submit(tx, addr):
        return {"status": "PROCESSING", "swapDetails": {}}

    async def status(addr):
        return {"status": "SUCCESS", "swapDetails": {"amountOutFormatted": "0.1", "destinationChainTxHashes": [{"hash": "abc", "explorerUrl": "x"}]}}

    async def prices(coins):
        return {c: PRICES.get(c, 1.0) for c in coins}

    async def history(coin, days=30):
        return HISTORY.get(coin, [(i, 100.0) for i in range(30)])

    async def protocol(slug):
        return PROTOCOLS.get(slug, {"tvl": 1e9, "tvl_7d_ago": 1e9, "oracles": [], "source": f"https://defillama.com/protocol/{slug}"})

    async def rpc(method, params):
        if method == "getAccountInfo":
            return {"value": {"owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"}}
        return {"value": {"blockhash": "EkSnNWid2cvwEVnVx9aBqawnmiCNiDgp3gUdkDPTKN1N"}}

    for mod, name, fn in ((aurora, "quote", quote), (aurora, "submit_deposit", submit), (aurora, "status", status),
                          (market, "prices", prices), (market, "history", history), (market, "protocol", protocol),
                          (wallet, "_rpc", rpc)):
        monkeypatch.setattr(mod, name, fn)


async def seeded():
    await universe.seed()
    await universe.resolve_aurora([
        {"blockchain": "sol", "assetId": SOL_ID, "symbol": "SOL"},
        {"blockchain": "sol", "assetId": USDC_ID, "symbol": "USDC", "contractAddress": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"},
        {"blockchain": "eth", "assetId": "nep141:eth.omft.near", "symbol": "ETH"}])


async def test_map_keeps_only_verbatim_quotes_and_defillama_oracles(monkeypatch):
    await seeded()
    PROTOCOLS["kamino-lend"] = {"tvl": 1e9, "tvl_7d_ago": 1e9, "oracles": [("Pyth", "Aggregator"), ("Switchboard", "Aggregator")],
                                "source": "https://defillama.com/protocol/kamino-lend"}
    PROTOCOLS["drift-trade"] = {"tvl": 1e9, "tvl_7d_ago": 1e9, "oracles": [("Pyth", "Primary")], "source": "https://defillama.com/protocol/drift-trade"}
    assert await mapper.oracle_edges() == 3
    assert await mapper.oracle_edges() == 0                                   # idempotent

    page = "Kamino Lend accepts JitoSOL as collateral in its main market. Prices are read on chain."

    async def text(url):
        return page

    async def fake_llm(output, **kw):
        return mapper.Deps(deps=[
            mapper.Dep(target="jitosol", kind="collateral", quote="Kamino Lend accepts JitoSOL as collateral in its main market."),
            mapper.Dep(target="wormhole", kind="bridge", quote="Kamino bridges every asset through Wormhole each day."),   # not on the page
            mapper.Dep(target="nonexistent", kind="venue", quote="Kamino Lend accepts JitoSOL as collateral in its main market.")])

    monkeypatch.setattr(mapper, "page_text", text)
    monkeypatch.setattr(llm, "structured", fake_llm)
    assert await mapper.doc_edges("kamino") == {"kept": 1, "dropped": 2}
    async with session() as s:
        e = (await s.execute(ChainEdge.__table__.select().where(ChainEdge.src == "kamino", ChainEdge.kind == "collateral"))).one()
        assert e.dst == "jitosol" and e.verified and e.source_url.startswith("https://docs.kamino")

    reached = {r["id"]: r for r in await readacross.reach("pyth")}
    assert {"kamino", "drift"} <= reached.keys()
    assert reached["kamino"]["path"][0]["source_url"] == "https://defillama.com/protocol/kamino-lend"
    jito = {r["id"]: r for r in await readacross.reach("jito")}
    assert jito["jitosol"]["strength"] == 1.0 and jito["kamino"]["hops"] == 2   # JitoSOL's issuer -> Kamino via collateral


async def test_intent_flow_limits_and_ownership():
    w = await world()
    await seeded()
    ana, bob = await login("ana@alpha.com"), await login("bob@beta.com")
    try:
        assert (await ana.post("/chain/intents", json={"node_id": "sol", "side": "buy", "amount_usd": 30, "wallet": WALLET})).status_code == 409
        assert (await ana.post("/chain/intents", json={"node_id": "jupiter", "side": "buy", "amount_usd": 5})).status_code == 409   # not tradable
        r = await ana.post("/chain/intents", json={"node_id": "sol", "side": "buy", "amount_usd": 20, "wallet": WALLET, "confidential": True})
        assert r.status_code == 201, r.text
        it = r.json()
        assert it["status"] == "proposed" and it["amount"] == "20000000" and it["origin"] == "USDC" and it["destination"] == "SOL"
        assert QUOTES[-1]["dry"] is True and aurora.quote_body(**QUOTES[-1])["confidentiality"] == "advanced"
        assert (await bob.post(f"/chain/intents/{it['id']}/approve", json={"wallet": WALLET})).status_code == 404   # not his
        assert (await ana.get(f"/chain/intents/{it['id']}/tx")).status_code == 409                                    # approve first

        r = await ana.post(f"/chain/intents/{it['id']}/approve", json={"wallet": WALLET})
        assert r.json()["status"] == "awaiting_deposit" and r.json()["deposit_address"] == DEPOSIT and QUOTES[-1]["dry"] is False
        tx = (await ana.get(f"/chain/intents/{it['id']}/tx")).json()
        msg = Transaction.from_bytes(base58.b58decode(tx["tx"])).message
        assert str(msg.account_keys[0]) == WALLET and len(msg.instructions) == 2                             # create ATA + transfer
        assert (await ana.post(f"/chain/intents/{it['id']}/deposit", json={"tx": "5" * 88})).json()["status"] == "PROCESSING"
        done = (await ana.post(f"/chain/intents/{it['id']}/refresh")).json()
        assert done["status"] == "SUCCESS" and done["fills"]["destination_txs"][0]["hash"] == "abc"

        # $20 counted today; another $25 would pass the $40 daily cap
        r2 = await ana.post("/chain/intents", json={"node_id": "sol", "side": "buy", "amount_usd": 25, "wallet": WALLET})
        assert r2.status_code == 409 and "daily" in r2.json()["detail"]
        settings().chain_trading_enabled = False
        r3 = await ana.post("/chain/intents", json={"node_id": "sol", "side": "sell", "amount_usd": 5, "wallet": WALLET})
        assert r3.status_code == 409 and "kill switch" in r3.json()["detail"]
        assert w and (await bob.get("/chain/intents")).json() == []
    finally:
        await ana.aclose()
        await bob.aclose()


async def test_rules_propose_and_respect_kill_facts():
    await seeded()
    async with session() as s:
        dip = ChainStrategy(user_id=1, name="Dip", node_id="sol", rule="dip_buy", params={"amount_usd": 10, "dip_pct": 8}, wallet=WALLET)
        guard = ChainStrategy(user_id=1, name="Guard", node_id="sol", rule="thesis_guard", params={"amount_usd": 10}, wallet=WALLET,
                              kill_facts=[{"metric": "tvl_change_7d", "node": "jito", "op": "<", "value": -20, "label": "Jito TVL down 20%+"}])
        s.add_all([dip, guard])
        await s.commit()
        HISTORY["coingecko:solana"] = [(i, 100.0) for i in range(29)] + [(29, 85.0)]
        d, it = await rules.evaluate(s, dip)
        assert d["action"] == "buy" and it and it.side == "buy" and it.status == "proposed"
        d, it = await rules.evaluate(s, dip)
        assert it is None                                                              # one open proposal at a time / cooldown
        d, it = await rules.evaluate(s, guard)
        assert d["action"] == "hold" and d["reason"] == "Thesis intact"
        PROTOCOLS["jito-liquid-staking"] = {"tvl": 7e8, "tvl_7d_ago": 1e9, "oracles": [], "source": "https://defillama.com/protocol/jito-liquid-staking"}
        d, it = await rules.evaluate(s, guard)
        assert d["action"] == "sell" and it.side == "sell" and "Jito TVL" in it.reason
        assert d["kill_facts"][0]["fired"] and d["kill_facts"][0]["source"].endswith("jito-liquid-staking")
        dip.kill_facts = [{"metric": "tvl_change_7d", "node": "jito", "op": "<", "value": -20, "label": "Jito TVL down"}]
        await s.execute(ChainIntent.__table__.delete())
        d, it = await rules.evaluate(s, dip)
        assert d["action"] == "hold" and d["reason"].startswith("Paused") and it is None
        await s.commit()


async def test_cross_chain_buy_compare_and_timeline(monkeypatch):
    """Pay USDC on Base, receive SOL on Solana: refunds go to the Base address, the QR / timeline record each step."""
    await seeded()
    toks = [{"blockchain": "base", "symbol": "USDC", "assetId": "nep141:base-usdc", "contractAddress": "0x8335", "decimals": 6, "price": 1.0},
            {"blockchain": "btc", "symbol": "BTC", "assetId": "nep141:btc.omft.near", "decimals": 8, "price": 80000.0}]

    async def tokens(force=False):
        return toks

    monkeypatch.setattr(aurora, "tokens", tokens)
    w = await world()
    ana = await login("ana@alpha.com")
    try:
        opts = (await ana.get("/chain/pay-options")).json()
        assert {(o["chain"], o["symbol"], o["how"]) for o in opts} == {("base", "USDC", "evm"), ("btc", "BTC", "address")}
        body = {"node_id": "sol", "side": "buy", "amount_usd": 10, "wallet": WALLET, "pay_with": "nep141:base-usdc"}
        assert (await ana.post("/chain/compare", json=body)).status_code == 409             # a refund address is required
        evm = "0x742d35Cc6634C0532925a3b844Bc454e4438f44e"
        c = (await ana.post("/chain/compare", json=body | {"refund_to": evm})).json()
        assert {"public", "confidential", "cost_bps"} <= c.keys() and c["pay"] == "USDC on Base"
        assert {q["confidential"] for q in QUOTES[-2:]} == {False, True} and all(q["refund_to"] == evm for q in QUOTES[-2:])

        it = (await ana.post("/chain/intents", json=body | {"refund_to": evm})).json()
        assert it["origin_chain"] == "base" and it["pay_how"] == "evm" and it["chain_id"] == "0x2105" and it["amount"] == "10000000"
        assert (await ana.get(f"/chain/intents/{it['id']}/qr.svg")).status_code == 409
        it = (await ana.post(f"/chain/intents/{it['id']}/approve", json={"wallet": WALLET})).json()
        assert it["deposit_address"] == DEPOSIT and aurora.quote_body(**QUOTES[-1])["refundTo"] == evm
        assert (await ana.get(f"/chain/intents/{it['id']}/tx")).status_code == 409         # not a Solana deposit
        qr = await ana.get(f"/chain/intents/{it['id']}/qr.svg")
        assert qr.status_code == 200 and qr.text.lstrip().startswith("<?xml") or "<svg" in qr.text
        it = (await ana.post(f"/chain/intents/{it['id']}/deposit", json={"tx": "0x" + "a" * 64})).json()
        assert it["deposit_explorer"] == "https://basescan.org/tx/0x" + "a" * 64
        it = (await ana.post(f"/chain/intents/{it['id']}/refresh")).json()
        steps = [st["step"] for st in it["timeline"]]
        assert steps[0] == "Proposed" and "Approved: live quote on mainnet" in steps and steps[-1] == "Delivered to the Solana wallet"
        assert it["timeline"][-1]["destination_txs"][0]["hash"] == "abc"
        assert w
    finally:
        await ana.aclose()


async def test_edge_detail_shows_exposure_share_and_meaning():
    await seeded()
    PROTOCOLS["jito-liquid-staking"] = {"tvl": 1e9, "tvl_7d_ago": 1e9, "oracles": [], "source": "https://defillama.com/protocol/jito-liquid-staking"}
    async with session() as s:
        s.add(ChainEdge(src="kamino", dst="jitosol", kind="collateral", quote="Kamino's main market holds $95m of JITOSOL.",
                        source_url="https://api.kamino.finance/x", verified=True, exposure_usd=95e6))
        await s.commit()
        eid = (await s.execute(ChainEdge.__table__.select().where(ChainEdge.kind == "collateral"))).one().id
    w = await world()
    ana = await login("ana@alpha.com")
    try:
        d = (await ana.get(f"/chain/edges/{eid}")).json()
        assert d["src"]["id"] == "kamino" and d["dst"]["id"] == "jitosol" and d["weight"] == 0.8
        assert d["share_of_dst"] == pytest.approx(0.095) and d["dst_metrics"]["supply"]["via"] == "Jito"   # LST supply = issuer TVL
        assert "collateral" in d["meaning"] and "Kamino" in d["question"]
        assert (await ana.get("/chain/edges/999999")).status_code == 404
        assert w
    finally:
        await ana.aclose()


async def test_refund_test_intent_is_refunded_and_explained(monkeypatch):
    """A refund test is a real intent with 0.01% slippage; when Aurora refunds, the user sees what came back, where, why."""
    await seeded()

    async def refunded(addr):
        return {"status": "REFUNDED", "swapDetails": {"refundedAmountFormatted": "4.99", "refundedAmountUsd": "4.99",
                                                      "refundReason": "slippage exceeded", "originChainTxHashes": [{"hash": "r1", "explorerUrl": "x"}]}}

    monkeypatch.setattr(aurora, "status", refunded)
    w = await world()
    ana = await login("ana@alpha.com")
    try:
        it = (await ana.post("/chain/intents", json={"node_id": "sol", "side": "buy", "amount_usd": 5, "wallet": WALLET,
                                                    "refund_test": True})).json()
        assert it["refund_test"] and it["live"] is False and QUOTES[-1]["slippage_bps"] == 1
        assert aurora.quote_body(**QUOTES[-1])["slippageTolerance"] == 1
        it = (await ana.post(f"/chain/intents/{it['id']}/approve", json={"wallet": WALLET})).json()
        assert it["live"] and QUOTES[-1]["slippage_bps"] == 1
        it = (await ana.post(f"/chain/intents/{it['id']}/deposit", json={"tx": "5" * 88})).json()
        it = (await ana.post(f"/chain/intents/{it['id']}/refresh")).json()
        assert it["status"] == "REFUNDED" and it["refund"]["amount"] == "4.99" and it["refund"]["to"] == WALLET
        last = it["timeline"][-1]
        assert last["step"] == "Refunded to the paying address" and last["reason"] == "slippage exceeded" and last["origin_txs"][0]["hash"] == "r1"
        assert w
    finally:
        await ana.aclose()

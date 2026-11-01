"""Blockchain theses: map nodes become entities with safe aliases; on-chain readings become claims once a day (changes
as fractions); a thesis kill fact on such a metric fires through the normal monitor; a strategy linked to that thesis
proposes the exit; the draft prompt switches to the on-chain vocabulary when blockchain assets are in play."""

import pytest
from sqlalchemy import select

from rejo.chain import entities, market, publish, rules, universe
from rejo.db import ChainStrategy, Claim, Entity, EntityAlias, Falsifier, Thesis, ThesisEvent, session
from rejo.thesis import build, monitor

READINGS: dict[str, dict[str, float]] = {}


@pytest.fixture(autouse=True)
def fake_market(monkeypatch):
    READINGS.clear()

    async def metric(name, node):
        v = READINGS.get(node.id, {}).get(name)
        return (v, f"https://defillama.com/protocol/{node.llama_slug}") if v is not None else (None, "")

    async def prices(coins):
        return {c: 100.0 for c in coins}

    monkeypatch.setattr(market, "metric", metric)
    monkeypatch.setattr(market, "prices", prices)


async def seeded():
    await universe.seed()
    await universe.resolve_aurora([{"blockchain": "sol", "assetId": "nep141:sol.omft.near"},
                                   {"blockchain": "sol", "assetId": "nep141:usdc", "contractAddress": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"}])
    async with session() as s:
        s.add(Entity(kind="company", name="Coinbase Global", ticker="COIN", industry="financials"))
        s.add(Entity(kind="technology", name="Solana"))          # created earlier by the news extractor
        s.add(EntityAlias(alias="solana", entity_id=2, rule="extracted"))
        await s.commit()
    return await entities.sync()


async def test_nodes_become_entities_with_safe_aliases():
    out = await seeded()
    assert out["adopted"] == 1 and out["listed"] == 1
    async with session() as s:
        aliases = dict((await s.execute(select(EntityAlias.alias, EntityAlias.entity_id))).all())
        jito = await s.get(Entity, aliases["jito"])
        assert jito.kind == "protocol" and jito.industry == "blockchain" and jito.ticker is None and jito.meta["chain_node"] == "jito"
        assert aliases["jto"] == jito.id                                   # a 3+ letter symbol is an alias
        assert "w" not in aliases and "ray" not in aliases                 # ambiguous symbols are not
        sol = await s.get(Entity, aliases["solana"])
        assert sol.id == 2 and sol.kind == "chain"                         # the extractor's "Solana" was adopted
        coin = await s.scalar(select(Entity).where(Entity.ticker == "COIN"))
        assert coin.industry == "blockchain" and coin.stage == "On/off-ramps & treasuries"


async def test_readings_publish_once_a_day_and_fire_kill_facts():
    await seeded()
    async with session() as s:
        jito = await s.scalar(select(Entity).where(Entity.meta["chain_node"].astext == "jito"))
        t = Thesis(question="Will Jito keep its staking share?", title="Jito keeps share", claim="...", status="active", user_id=1)
        s.add(t)
        await s.flush()
        s.add(Falsifier(thesis_id=t.id, description="Jito TVL falls 20% in a week", entities=["Jito"], entity_ids=[jito.id],
                        metric="tvl_change_7d", comparator="<", threshold=-0.2, effect="kill_risk", status="open"))
        await s.commit()
        tid, jid = t.id, jito.id

    READINGS["jito"] = {"tvl": 1.0e9, "tvl_change_7d": -31.0, "price": 0.37}
    ids = await publish.publish(only=["jito"])
    assert len(ids) == 3 and await publish.publish(only=["jito"]) == []    # once a day
    async with session() as s:
        c = await s.scalar(select(Claim).where(Claim.id.in_(ids), Claim.metric == "tvl_change_7d"))
        assert c.unit == "ratio" and c.value == pytest.approx(-0.31) and c.source_id == publish.CHAIN_SOURCE
        assert c.entity_ids == [jid] and "fell 31.0%" in c.text

    m = await monitor.run(judge=False)
    assert m["triggered"] == 1
    async with session() as s:
        ev = await s.scalar(select(ThesisEvent).where(ThesisEvent.thesis_id == tid, ThesisEvent.kind == "kill_risk"))
        assert ev and ev.match == "metric"
        assert (await s.get(Thesis, tid)).status == "needs_review"

        st = ChainStrategy(user_id=1, name="Guard SOL", node_id="sol", rule="thesis_guard", params={"amount_usd": 10},
                           wallet="9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM", thesis_id=tid)
        s.add(st)
        await s.commit()
        d, it = await rules.evaluate(s, st)
        assert d["action"] == "sell" and it.side == "sell" and "Thesis: Jito TVL falls" in it.reason
        assert d["kill_facts"][0]["source"] == f"/theses/{tid}?tab=events"


async def test_draft_uses_onchain_vocabulary_for_blockchain_assets():
    await seeded()
    READINGS["kamino"] = {"tvl": 1.2e9, "fees_7d": 2.0e6}
    await publish.publish(only=["kamino"])
    async with session() as s:
        k = await s.scalar(select(Entity).where(Entity.meta["chain_node"].astext == "kamino"))
        coin = await s.scalar(select(Entity).where(Entity.ticker == "COIN"))
        assert await build.is_blockchain([k.id]) and not await build.is_blockchain([])
        rows = await build.quant_evidence(s, [k.id, coin.id], set(), None)
        assert {c.metric for c, _ in rows} == {"tvl", "fees_7d"}
    assert "tvl_change_7d" in build.CRYPTO_DRAFT and "blockchain" in build.PLAN_SYSTEM

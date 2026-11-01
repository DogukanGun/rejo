"""Blockchain readings -> claims (the pattern of rejo/quant/publish.py). Once a day per asset: one fact-sheet item and
one claim per metric (price, 7-day price change, price vs 20-day average, TVL or stablecoin supply, 7-day TVL change,
7-day fees), tagged with the asset's entity. They then take the same path as every other number: scored, matched
against kill facts (by metric, never by text), judged against pillars. Changes are fractions (unit "ratio"), money in
USD units, so falsifier thresholds compare like for like."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, date, datetime

from sqlalchemy import select

from rejo.chain import market
from rejo.db import ChainNode, Claim, Entity, Item, Source, session

log = logging.getLogger(__name__)
CHAIN_SOURCE = "rejo:chain-data"
METRICS = ("price", "price_change_7d", "vs_avg_20d", "tvl", "tvl_change_7d", "fees_7d")
RATIO = {"price_change_7d", "vs_avg_20d", "tvl_change_7d"}


async def ensure_source(s) -> None:
    if not await s.get(Source, CHAIN_SOURCE):
        s.add(Source(id=CHAIN_SOURCE, name="On-chain and market data: DefiLlama TVL, fees, supply, prices (rejo)",
                     channel="Markets", kind="derived", tier="B", resolve_status="resolved", access_method="derived", layers=[]))
        await s.flush()


def money(v: float) -> str:
    a = abs(v)
    return f"${v / 1e9:,.2f}bn" if a >= 1e9 else f"${v / 1e6:,.1f}m" if a >= 1e6 else f"${v:,.4g}"


def sentence(name: str, m: str, v: float, supply: bool) -> str:
    what = "circulating supply" if supply else "TVL"
    return {
        "price": f"{name} trades at {money(v) if v >= 100 else f'${v:,.4f}'}.",
        "price_change_7d": f"{name}'s price {'rose' if v >= 0 else 'fell'} {abs(v):.1%} over the last 7 days.",
        "vs_avg_20d": f"{name} trades {abs(v):.1%} {'above' if v >= 0 else 'below'} its 20-day average price.",
        "tvl": f"{name} {what} is {money(v)}.",
        "tvl_change_7d": f"{name} {what} {'grew' if v >= 0 else 'fell'} {abs(v):.1%} over the last 7 days.",
        "fees_7d": f"{name} generated {money(v)} in fees over the last 7 days.",
    }[m]


async def readings(node: ChainNode) -> tuple[list[tuple[str, float, str]], bool]:
    """(metric, value, source url) for every metric DefiLlama has for this node."""
    out = []
    supply = bool(node.llama_slug and node.llama_slug.startswith("stable:"))
    for m in METRICS:
        try:
            v, src = await market.metric(m, node)
        except Exception as exc:   # one missing series must not drop the others
            log.info("chain metric %s %s: %s", node.id, m, exc)
            continue
        if v is None or (m in ("tvl", "fees_7d") and not v):   # "$0 TVL" for an oracle or a chain token says nothing
            continue
        out.append((m, v / 100 if m in RATIO else float(v), src))
    return out, supply


async def publish(day: date | None = None, only: list[str] | None = None, concurrency: int = 6) -> list[int]:
    """Today's readings for every node with an entity; a metric already published today is skipped."""
    day = day or datetime.now(UTC).date()
    async with session() as s:
        q = select(ChainNode).where(ChainNode.entity_id.isnot(None))
        if only:
            q = q.where(ChainNode.id.in_(only))
        nodes = (await s.scalars(q)).all()
    sem = asyncio.Semaphore(concurrency)

    async def one(n):
        async with sem:
            return n, await readings(n)

    got = await asyncio.gather(*(one(n) for n in nodes))
    new: list[int] = []
    async with session() as s:
        await ensure_source(s)
        for node, (rows, supply) in got:
            if not rows:
                continue
            ent = await s.get(Entity, node.entity_id)
            done = set((await s.scalars(select(Claim.metric).where(
                Claim.source_id == CHAIN_SOURCE, Claim.entity_ids.contains([ent.id]), Claim.as_of == day))).all())
            first = not await s.scalar(select(Claim.id).where(Claim.source_id == CHAIN_SOURCE, Claim.entity_ids.contains([ent.id])).limit(1))
            keep = [(m, v, src, sentence(node.name, m, v, supply)) for m, v, src in rows if m not in done]
            if not keep:
                continue
            body = f"On-chain and market data for {node.name} on {day} (DefiLlama).\n\n" + "\n".join(t for *_, t in keep)
            url = next((src for m, _, src, _ in keep if "defillama.com" in src), keep[0][2])
            h = hashlib.sha256(f"{CHAIN_SOURCE}|{node.id}|{day}|{body}".encode()).hexdigest()
            item = Item(content_hash=h, source_id=CHAIN_SOURCE, title=f"{node.name} on-chain data {day}", body=body, url=url,
                        published_at=datetime.now(UTC), kind="dataset", extract_status="skipped",
                        meta={"chain_node": node.id, "quant": True})
            s.add(item)
            await s.flush()
            for m, v, src, text in keep:
                c = Claim(item_id=item.id, source_id=CHAIN_SOURCE, text=text, quote=text, quote_start=body.index(text),
                          entities=[node.name], entity_ids=[ent.id], metric=m, metric_key=m, value=v,
                          unit="ratio" if m in RATIO else "USD", as_of=day, valid_from=day,
                          evidence_class="signal" if m.startswith(("price", "vs_")) else "factual", layers=[],
                          status="single_source", industries=["blockchain"], stage=ent.stage, sectors=["Digital Assets"],
                          status_note=f"DefiLlama data: {src}",
                          direction=("up" if v > 0 else "down") if m in RATIO else None,
                          score=50.0 if first else None, decision="monitor" if first else None)
                s.add(c)
                await s.flush()
                new.append(c.id)
        await s.commit()
    return new


MEANING = {"oracle": "reads its prices from", "collateral": "accepts as collateral", "built_on": "runs on", "stake": "is staked",
           "issuer": "is issued by", "bridge": "moves assets through", "venue": "trades through", "integrates": "depends on"}


async def publish_edges(day: date | None = None) -> list[int]:
    """The map's connections as claims (one per edge; again only when its exposure moved 10%+), tagged with both ends,
    so a thesis can cite "Drift reads its prices from Pyth" the way it cites any fact. Quote = the edge's evidence."""
    from rejo.db import ChainEdge

    day = day or datetime.now(UTC).date()
    new: list[int] = []
    async with session() as s:
        await ensure_source(s)
        nodes = {n.id: n for n in (await s.scalars(select(ChainNode).where(ChainNode.entity_id.isnot(None)))).all()}
        last = {c.metric_key: c for c in (await s.scalars(select(Claim).where(
            Claim.source_id == CHAIN_SOURCE, Claim.metric_key.like("edge:%")).order_by(Claim.id))).all()}
        rows = []
        for e in (await s.scalars(select(ChainEdge).order_by(ChainEdge.id))).all():
            a, b = nodes.get(e.src), nodes.get(e.dst)
            if not a or not b:
                continue
            key, prev = f"edge:{e.src}:{e.dst}:{e.kind}", last.get(f"edge:{e.src}:{e.dst}:{e.kind}")
            if prev is not None and not (e.exposure_usd and prev.value and abs(e.exposure_usd / prev.value - 1) >= 0.10):
                continue
            size = f" ({money(e.exposure_usd)} at stake)" if e.exposure_usd else ""
            text = f"{a.name} {MEANING.get(e.kind, 'depends on')} {b.name}{size}. Evidence: {e.quote}"
            rows.append((e, a, b, key, text))
        if not rows:
            return new
        body = f"Dependency map of blockchain assets on {day} (rejo, from DefiLlama, Kamino and protocol docs).\n\n" \
               + "\n".join(t for *_, t in rows)
        h = hashlib.sha256(f"{CHAIN_SOURCE}|edges|{day}|{body}".encode()).hexdigest()
        item = Item(content_hash=h, source_id=CHAIN_SOURCE, title=f"Blockchain dependency map {day}", body=body,
                    url=rows[0][0].source_url, published_at=datetime.now(UTC), kind="dataset", extract_status="skipped",
                    meta={"chain_edges": True, "quant": True})
        s.add(item)
        await s.flush()
        for e, a, b, key, text in rows:
            ea, eb = await s.get(Entity, a.entity_id), await s.get(Entity, b.entity_id)
            c = Claim(item_id=item.id, source_id=CHAIN_SOURCE, text=text, quote=text, quote_start=body.index(text),
                      entities=[a.name, b.name], entity_ids=[ea.id, eb.id], metric="exposure_usd" if e.exposure_usd else "dependency",
                      metric_key=key, value=e.exposure_usd, unit="USD" if e.exposure_usd else None, as_of=day, valid_from=day,
                      evidence_class="factual", layers=[], status="single_source", industries=["blockchain"], stage=ea.stage,
                      sectors=["Digital Assets"], status_note=f"Dependency map; source: {e.source_url}",
                      score=50.0, decision="monitor")
            s.add(c)
            await s.flush()
            new.append(c.id)
        await s.commit()
    return new


async def run(only: list[str] | None = None) -> dict:
    """Worker job: publish, then send the readings down the same path as news (score, kill facts, beliefs, ripples)."""
    from rejo.quant.run import downstream

    ids = await publish(only=only)
    edges = [] if only else await publish_edges()
    out = {"claims": len(ids), "dependency_claims": len(edges)}
    ids = ids + edges
    if ids:
        out |= await downstream(ids)
    return out

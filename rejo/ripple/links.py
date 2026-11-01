"""Economic-link graph: curated AI-stack supply chain + links extracted from evidence + co-mention peers.

Directed edges src -> dst:
  supplier_of   src sells to dst       (ASML -> TSMC, TSMC -> NVIDIA, NVIDIA -> Microsoft)
  competitor_of src competes with dst  (stored both ways)
  partner_of    strategic partnership  (stored both ways)
  peer          co-mentioned often     (stored both ways, weak)
"""

from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Entity, EntityAlias, EntityLink, session
from rejo.evidence.entities import normalise

S = "supplier_of"
SEED: list[tuple[str, str, str, float, str]] = [
    # equipment -> fabs / memory
    *[("ASML", d, S, 0.8, "EUV/DUV lithography") for d in ("TSMC", "Samsung Electronics", "Intel", "SK hynix", "Micron Technology")],
    *[("Tokyo Electron", d, S, 0.6, "etch/deposition tools") for d in ("TSMC", "Samsung Electronics", "SK hynix", "Micron Technology")],
    *[("Lam Research", d, S, 0.6, "etch/deposition tools") for d in ("TSMC", "Samsung Electronics", "SK hynix", "Micron Technology")],
    *[("Applied Materials", d, S, 0.6, "wafer fab equipment") for d in ("TSMC", "Samsung Electronics", "Intel")],
    # foundry -> chip designers
    *[("TSMC", d, S, 0.9, "leading-edge foundry + CoWoS") for d in ("NVIDIA", "Advanced Micro Devices", "Apple", "Broadcom", "Marvell Technology", "Qualcomm", "MediaTek")],
    # memory (HBM) -> accelerators
    ("SK hynix", "NVIDIA", S, 0.9, "HBM"), ("SK hynix", "Advanced Micro Devices", S, 0.6, "HBM"),
    ("Micron Technology", "NVIDIA", S, 0.7, "HBM"), ("Samsung Electronics", "NVIDIA", S, 0.6, "HBM"),
    ("Samsung Electronics", "Advanced Micro Devices", S, 0.6, "HBM"),
    # accelerators -> hyperscalers / neoclouds / labs
    *[("NVIDIA", d, S, 0.8, "GPUs / systems") for d in ("Microsoft", "Amazon", "Alphabet", "Meta Platforms", "Oracle", "CoreWeave", "Nebius", "xAI")],
    *[("Advanced Micro Devices", d, S, 0.6, "Instinct GPUs") for d in ("Microsoft", "Meta Platforms", "Oracle", "OpenAI")],
    ("Broadcom", "Alphabet", S, 0.8, "TPU ASIC"), ("Broadcom", "Meta Platforms", S, 0.6, "custom ASIC"), ("Broadcom", "OpenAI", S, 0.5, "custom ASIC"),
    ("Marvell Technology", "Amazon", S, 0.6, "Trainium / custom silicon"),
    ("Arm Holdings", "NVIDIA", S, 0.5, "CPU IP"), ("Arm Holdings", "Apple", S, 0.5, "CPU IP"), ("Arm Holdings", "Qualcomm", S, 0.5, "CPU IP"),
    # datacentre power & infrastructure
    *[("Vertiv", d, S, 0.6, "power + cooling") for d in ("Microsoft", "Amazon", "Alphabet", "Meta Platforms", "CoreWeave", "Digital Realty")],
    ("GE Vernova", "Vistra", S, 0.5, "gas turbines"), ("GE Vernova", "Constellation Energy", S, 0.5, "turbines / grid"),
    ("Constellation Energy", "Microsoft", S, 0.6, "nuclear PPA"), ("Constellation Energy", "Meta Platforms", S, 0.5, "nuclear PPA"),
    ("Bloom Energy", "Oracle", S, 0.5, "on-site fuel cells"),
    # compute providers -> labs / hyperscalers
    ("CoreWeave", "Microsoft", S, 0.7, "GPU cloud capacity"), ("CoreWeave", "OpenAI", S, 0.7, "GPU cloud capacity"),
    ("Nebius", "Microsoft", S, 0.6, "GPU cloud capacity"), ("Oracle", "OpenAI", S, 0.7, "OCI capacity"),
    ("Microsoft", "OpenAI", S, 0.8, "Azure compute"), ("Amazon", "Anthropic", S, 0.8, "AWS compute"), ("Alphabet", "Anthropic", S, 0.7, "TPU / GCP compute"),
]
PAIRS: list[tuple[str, str, str, float]] = [
    ("NVIDIA", "Advanced Micro Devices", "competitor_of", 0.8), ("NVIDIA", "Intel", "competitor_of", 0.4),
    ("SK hynix", "Samsung Electronics", "competitor_of", 0.9), ("SK hynix", "Micron Technology", "competitor_of", 0.9),
    ("Samsung Electronics", "Micron Technology", "competitor_of", 0.8), ("TSMC", "Intel", "competitor_of", 0.5),
    ("TSMC", "Samsung Electronics", "competitor_of", 0.5), ("OpenAI", "Anthropic", "competitor_of", 0.8),
    ("OpenAI", "Alphabet", "competitor_of", 0.6), ("OpenAI", "xAI", "competitor_of", 0.5), ("Anthropic", "DeepSeek", "competitor_of", 0.4),
    ("Microsoft", "Amazon", "competitor_of", 0.6), ("Microsoft", "Alphabet", "competitor_of", 0.6), ("Amazon", "Alphabet", "competitor_of", 0.6),
    ("CoreWeave", "Nebius", "competitor_of", 0.7), ("CoreWeave", "Oracle", "competitor_of", 0.5),
    ("Broadcom", "Marvell Technology", "competitor_of", 0.6), ("Microsoft", "OpenAI", "partner_of", 0.8),
    ("Amazon", "Anthropic", "partner_of", 0.8),
]
NEW_ENTITIES = {"Tokyo Electron": None, "Lam Research": "LRCX", "Applied Materials": "AMAT", "Apple": "AAPL",
                "Qualcomm": "QCOM", "MediaTek": None}


async def _entity(s, name: str) -> int:
    key = name.lower()
    eid = await s.scalar(select(EntityAlias.entity_id).where(EntityAlias.alias.in_([key, normalise(name)])).limit(1))
    if eid:
        return eid
    from sqlalchemy import func

    eid = await s.scalar(select(Entity.id).where(func.lower(Entity.name) == key).order_by(Entity.id).limit(1))
    if eid:
        return eid
    e = Entity(kind="company", name=name, ticker=NEW_ENTITIES.get(name))
    s.add(e)
    await s.flush()
    for a in {key, normalise(name)}:
        await s.execute(insert(EntityAlias).values(alias=a, entity_id=e.id, rule="seed").on_conflict_do_nothing())
    return e.id


async def upsert(s, src: int, dst: int, kind: str, weight: float, origin: str, note: str = "", claim_id: int | None = None) -> None:
    stmt = insert(EntityLink).values(src=src, dst=dst, kind=kind, weight=weight, origin=origin, note=note[:300],
                                     evidence_claim_ids=[claim_id] if claim_id else [])
    upd = {"weight": func_greatest(EntityLink.weight, stmt.excluded.weight)}
    if claim_id:
        upd["evidence_claim_ids"] = text(f"array_append(entity_links.evidence_claim_ids, {int(claim_id)})")
    await s.execute(stmt.on_conflict_do_update(constraint="uq_entity_link", set_=upd))


def func_greatest(a, b):
    from sqlalchemy import func

    return func.greatest(a, b)


async def seed() -> int:
    n = 0
    async with session() as s:
        for a, b, kind, w, note in SEED:
            await upsert(s, await _entity(s, a), await _entity(s, b), kind, w, "seed", note)
            n += 1
        for a, b, kind, w in PAIRS:
            ia, ib = await _entity(s, a), await _entity(s, b)
            await upsert(s, ia, ib, kind, w, "seed")
            await upsert(s, ib, ia, kind, w, "seed")
            n += 2
        await s.commit()
    return n


async def co_mention_peers(min_shared: int = 6, limit: int = 400) -> int:
    """Entities that keep appearing in the same claims become weak 'peer' links."""
    async with session() as s:
        rows = (await s.execute(text("""
            SELECT a.eid, b.eid, count(*) n FROM claims c
            CROSS JOIN LATERAL unnest(c.entity_ids) a(eid) CROSS JOIN LATERAL unnest(c.entity_ids) b(eid)
            WHERE a.eid < b.eid GROUP BY 1, 2 HAVING count(*) >= :m ORDER BY n DESC LIMIT :l"""), {"m": min_shared, "l": limit})).all()
        for a, b, n in rows:
            w = round(min(0.5, 0.1 + n / 100), 3)
            await upsert(s, a, b, "peer", w, "co_mention", f"{n} shared claims")
            await upsert(s, b, a, "peer", w, "co_mention", f"{n} shared claims")
        await s.commit()
    return len(rows)

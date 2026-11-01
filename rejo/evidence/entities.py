"""Entity resolution: deterministic rules first, a review queue for anything doubtful.

Order (dragonfly-brain IDENTITY.md, adapted to companies/tech):
  1. exact ticker ($NVDA / NVDA when the extractor tagged it as a ticker)
  2. exact alias (case-folded)
  3. normalised alias (legal suffixes and punctuation stripped)
  4. otherwise a new entity; if it is *close* to an existing one, a merge
     proposal goes to `review_queue` instead of a silent merge.
Every alias row records the rule that created it.
"""

from __future__ import annotations

import difflib
import re

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import Entity, EntityAlias, ReviewItem

_SUFFIX = re.compile(r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|ag|sa|nv|se|holdings?|group|llc|lp|technologies|technology)\b\.?", re.I)

# Seed: the AI stack's core names, so the common aliases resolve on day one.
SEED: list[tuple[str, str, str | None, list[str]]] = [
    ("company", "NVIDIA", "NVDA", ["nvidia corp", "nvda", "nvidia corporation"]),
    ("company", "Advanced Micro Devices", "AMD", ["amd"]),
    ("company", "Intel", "INTC", ["intel corp"]),
    ("company", "TSMC", "TSM", ["taiwan semiconductor", "taiwan semiconductor manufacturing", "tsmc"]),
    ("company", "SK hynix", None, ["sk hynix", "hynix", "skhynix"]),
    ("company", "Samsung Electronics", None, ["samsung", "samsung electronics"]),
    ("company", "Micron Technology", "MU", ["micron"]),
    ("company", "Broadcom", "AVGO", ["broadcom"]),
    ("company", "Marvell Technology", "MRVL", ["marvell"]),
    ("company", "Arm Holdings", "ARM", ["arm", "arm holdings"]),
    ("company", "ASML", "ASML", ["asml"]),
    ("company", "Synopsys", "SNPS", ["synopsys"]),
    ("company", "Microsoft", "MSFT", ["microsoft", "azure"]),
    ("company", "Alphabet", "GOOGL", ["google", "alphabet", "google cloud", "google deepmind", "deepmind"]),
    ("company", "Amazon", "AMZN", ["amazon", "aws", "amazon web services"]),
    ("company", "Meta Platforms", "META", ["meta", "facebook", "meta platforms"]),
    ("company", "Oracle", "ORCL", ["oracle", "oci"]),
    ("company", "CoreWeave", "CRWV", ["coreweave"]),
    ("company", "Nebius", "NBIS", ["nebius"]),
    ("company", "Digital Realty", "DLR", ["digital realty"]),
    ("company", "Vertiv", "VRT", ["vertiv"]),
    ("company", "GE Vernova", "GEV", ["ge vernova"]),
    ("company", "Constellation Energy", "CEG", ["constellation", "constellation energy"]),
    ("company", "Vistra", "VST", ["vistra"]),
    ("company", "Bloom Energy", "BE", ["bloom energy"]),
    ("company", "Caterpillar", "CAT", ["caterpillar"]),
    ("company", "OpenAI", None, ["openai", "open ai"]),
    ("company", "Anthropic", None, ["anthropic"]),
    ("company", "xAI", None, ["xai", "x.ai"]),
    ("company", "DeepSeek", None, ["deepseek"]),
    ("company", "Alibaba Qwen", None, ["qwen", "alibaba qwen"]),
    ("company", "Moonshot AI", None, ["moonshot", "moonshot ai", "kimi"]),
    ("technology", "High Bandwidth Memory", None, ["hbm", "hbm3e", "hbm4", "high bandwidth memory", "high-bandwidth memory"]),
    ("technology", "CoWoS", None, ["cowos", "chip-on-wafer-on-substrate"]),
    ("technology", "GPU", None, ["gpu", "gpus"]),
    ("market", "DRAM", None, ["dram"]),
    ("market", "NAND", None, ["nand", "nand flash"]),
    ("market", "Natural gas (Henry Hub)", None, ["henry hub", "natural gas"]),
]


def normalise(name: str) -> str:
    n = _SUFFIX.sub("", name.lower())
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


async def seed(s: AsyncSession) -> None:
    for kind, name, ticker, aliases in SEED:
        e = await s.scalar(select(Entity).where(Entity.name == name))
        if e is None:
            e = Entity(kind=kind, name=name, ticker=ticker)
            s.add(e)
            await s.flush()
        for a in {name.lower(), normalise(name), *(x.lower() for x in aliases), *( [ticker.lower()] if ticker else [])}:
            await s.execute(insert(EntityAlias).values(alias=a, entity_id=e.id, rule="seed").on_conflict_do_nothing())
    await s.commit()


class Resolver:
    """Per-batch cache over the alias table. Not thread-safe; one per extraction run."""

    def __init__(self, s: AsyncSession) -> None:
        self.s = s
        self.alias: dict[str, int] | None = None
        self.names: dict[int, str] = {}

    async def _load(self) -> None:
        rows = (await self.s.execute(select(EntityAlias.alias, EntityAlias.entity_id))).all()
        self.alias = {a: i for a, i in rows}
        self.names = {i: n for i, n in (await self.s.execute(select(Entity.id, Entity.name))).all()}

    async def resolve(self, name: str, kind: str = "company", ticker: str | None = None) -> int | None:
        if self.alias is None:
            await self._load()
        name = name.strip().lstrip("$")
        if len(name) < 2:
            return None
        for key, rule in ((ticker.lower() if ticker else None, "ticker"), (name.lower(), "alias"), (normalise(name), "normalised")):
            if key and key in self.alias:
                return self.alias[key]
        e = Entity(kind=kind if kind in ("company", "person", "technology", "product", "market", "place", "org") else "org",
                   name=name, ticker=None)
        self.s.add(e)
        await self.s.flush()
        for a in {name.lower(), normalise(name)}:
            if a:
                await self.s.execute(insert(EntityAlias).values(alias=a, entity_id=e.id, rule="extracted").on_conflict_do_nothing())
                self.alias[a] = e.id
        # Close to an existing entity? Propose, never merge silently.
        near = difflib.get_close_matches(normalise(name), list(self.alias), n=1, cutoff=0.88)
        if near and self.alias[near[0]] != e.id:
            other = self.alias[near[0]]
            self.s.add(ReviewItem(kind="entity_merge", ref=f"{e.id}->{other}",
                                  payload={"new": name, "existing": self.names.get(other, near[0]), "alias": near[0]}))
        self.names[e.id] = name
        return e.id


async def merge(s: AsyncSession, src: int, dst: int) -> None:
    """Fold entity `src` into `dst` everywhere it is referenced, then delete it. Irreversible by design: it is only
    used when `dst` is the canonical listed company and `src` an extracted duplicate of it."""
    from sqlalchemy import text

    if src == dst:
        return
    p = {"s": src, "d": dst}
    await s.execute(text("UPDATE entity_aliases SET entity_id = :d, rule = 'merged' WHERE entity_id = :s"), p)
    for table in ("claims", "falsifiers", "pillars", "autothesis_candidates"):
        await s.execute(text(f"""UPDATE {table} SET entity_ids = (SELECT array_agg(DISTINCT x) FROM unnest(array_replace(entity_ids, :s, :d)) x)
                                 WHERE :s = ANY(entity_ids)"""), p)
    await s.execute(text("UPDATE entity_links SET src = :d WHERE src = :s AND NOT EXISTS (SELECT 1 FROM entity_links l2 WHERE l2.src = :d AND l2.dst = entity_links.dst AND l2.kind = entity_links.kind)"), p)
    await s.execute(text("UPDATE entity_links SET dst = :d WHERE dst = :s AND NOT EXISTS (SELECT 1 FROM entity_links l2 WHERE l2.dst = :d AND l2.src = entity_links.src AND l2.kind = entity_links.kind)"), p)
    await s.execute(text("DELETE FROM entity_links WHERE src = :s OR dst = :s OR src = dst"), p)
    await s.execute(text("UPDATE ripples SET from_entity = :d WHERE from_entity = :s"), p)
    await s.execute(text("UPDATE ripples SET to_entity = :d WHERE to_entity = :s"), p)
    await s.execute(text("""INSERT INTO watchlist_entities (watchlist_id, entity_id) SELECT watchlist_id, :d FROM watchlist_entities
                            WHERE entity_id = :s ON CONFLICT DO NOTHING"""), p)
    await s.execute(text("DELETE FROM watchlist_entities WHERE entity_id = :s"), p)
    await s.execute(text("UPDATE fundamentals SET entity_id = :d WHERE entity_id = :s"), p)
    await s.execute(text("DELETE FROM entities WHERE id = :s"), p)


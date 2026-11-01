"""Item -> atomic, cited claims (cheap Grok), then deterministic verification.

A free keyword gate runs first: items that never mention the AI stack are marked
`skipped` without a model call (most off-stack X/Reddit/press noise).

The model proposes; code disposes. A claim survives only if its `quote` is
found verbatim (whitespace-normalised) in the item text, and the offset of
that match becomes the claim's locator. Claims about a fact "as of" a date
carry that date, which is what the blind-replay evaluation cuts on.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from rejo import llm
from rejo.config import settings
from rejo.db import Claim, Item, Source, session
from rejo.evidence.entities import Resolver
from rejo.evidence.metrics import canonical
from rejo.industry.chains import BY_SLUG, INDUSTRIES

log = logging.getLogger(__name__)

MAX_CHARS = 16_000  # per chunk
MAX_CHUNKS = 3      # long filings/transcripts: first chunks; the filings parser handles the rest

_STACK = re.compile(
    r"\b(ai|a\.i\.|artificial intelligence|llms?|gpus?|tpus?|nvidia|nvda|amd|intel|tsmc|asml|hbm|dram|nand|memory|"
    r"semiconductor|semis?|chips?|foundry|wafer|cowos|packaging|euv|data ?cent(er|re)s?|datacenters?|hyperscal\w*|"
    r"cloud|azure|aws|gcp|capex|inference|training|model|openai|anthropic|claude|gpt|gemini|grok|deepseek|qwen|"
    r"llama|agents?|copilot|cursor|coding|compute|power|grid|electricity|utilit\w+|gas|nuclear|turbine|"
    r"megawatt|gigawatt|mw|gw|interconnection|transmission|export controls?|broadcom|micron|hynix|samsung|arm|"
    r"oracle|coreweave|nebius|meta|microsoft|google|amazon|apple|robot\w*|benchmark|tokens?)\b", re.I)


_FIN = re.compile(
    r"\b(earnings|revenue|sales|profit|loss|margin|guidance|outlook|forecast|quarter|results|acquisition|acquire|merger|deal|"
    r"stake|contract|order|backlog|approval|approved|fda|trial|recall|lawsuit|settlement|fine|probe|antitrust|tariff|"
    r"sanction|rates?|inflation|jobs|payrolls|layoffs?|ceo|cfo|dividend|buyback|repurchase|downgrade|upgrade|price target|"
    r"shares|stock|bond|debt|ipo|bankruptcy|strike|production|shipments|capacity|plant|factory|launch|pricing|subscribers|"
    r"bookings|same-store|demand|supply|inventory|capex|investment|billion|million)\b", re.I)
PRIMARY_CHANNELS = {"Regulators", "Macro & central banks", "Filings & IR", "Company news (local)"}


class Gate:
    """Free relevance gate (no model call). AI-stack sources keep the stack vocabulary; market-wide sources need a
    covered company (or primary-record channel) plus a finance term. Primary channels pass by construction."""

    def __init__(self, universe_aliases: list[str]):
        names = sorted({a for a in universe_aliases if len(a) >= 4}, key=len, reverse=True)
        self.universe = re.compile(r"\b(" + "|".join(re.escape(a) for a in names) + r")\b", re.I) if names else None

    def __call__(self, item: Item, src: Source) -> bool:
        if item.kind in ("market", "dataset", "filing", "regulation", "release", "paper", "snapshot") or src.channel in PRIMARY_CHANNELS:
            return True
        text = f"{item.title} {item.body[:4000]}"
        if not (src.extra or {}).get("v2"):  # the original AI-stack tracker sources
            need = 1 if (src.channel == "X" and src.tier in ("A", "B")) else 2  # trusted experts: one stack term is enough
            if len(_STACK.findall(text)) >= need:
                return True
        if not _FIN.search(text):
            return False
        return src.channel == "Company news" or bool(self.universe and self.universe.search(text))


def on_topic(item: Item, src: Source) -> bool:
    """Back-compat: the AI-stack gate alone (used where no universe is loaded)."""
    return Gate([])(item, src)


async def load_gate(s) -> Gate:
    from rejo.db import Entity, EntityAlias

    rows = (await s.execute(select(EntityAlias.alias).join(Entity, Entity.id == EntityAlias.entity_id)
                            .where(Entity.in_universe.is_(True)))).scalars().all()
    return Gate(list(rows))


Sector = Literal["Information Technology", "Communication Services", "Consumer Discretionary", "Consumer Staples", "Health Care",
                 "Financials", "Industrials", "Energy", "Materials", "Utilities", "Real Estate"]
Theme = Literal["ai_stack", "energy_transition", "obesity_glp1", "defense", "reshoring", "consumer_health", "rates_credit",
                "china_exposure", "tariffs_trade", "housing", "travel", "ev_autos", "crypto", "biotech_pipeline", "macro"]


class XEntity(BaseModel):
    name: str
    kind: Literal["company", "person", "technology", "product", "market", "place", "org"]
    ticker: str | None = None


class XClaim(BaseModel):
    text: str = Field(description="One self-contained factual statement, rewritten to stand alone (name the subject).")
    quote: str = Field(description="The exact span from the source that supports it, copied verbatim, 5-60 words.")
    entities: list[XEntity]
    metric: str | None = Field(None, description="snake_case quantity name if the claim is quantitative, e.g. hbm_contract_price_qoq, datacenter_capex, gpu_rental_price_h100")
    value: float | None = None
    unit: str | None = Field(None, description="e.g. %, USD, USD/hour, GW, units")
    direction: Literal["up", "down", "flat"] | None = None
    as_of: str | None = Field(None, description="YYYY-MM-DD the fact refers to, if stated; else null")
    evidence_class: Literal["factual", "signal", "opinion"] = Field(
        description="factual = reported fact/number/event; signal = forward-looking indication, guidance, rumour, market price; opinion = view or argument")
    sectors: list[Sector] = Field(default_factory=list, description="GICS sectors the claim bears on")
    themes: list[Theme] = Field(default_factory=list, description="cross-sector investment themes it bears on, if any")
    layers: list[Literal["L1", "L2", "L3", "L4", "L5"]] = Field(default_factory=list,
        description="only for AI-stack claims: L1 energy/power, L2 semis/hardware, L3 cloud/DC infra, L4 models/labs, L5 apps/agents")
    industry: str | None = Field(None, description="the industry slug from the value-chain list it mainly bears on")
    stage: str | None = Field(None, description="the value-chain stage of that industry it is about, exactly as listed")
    kpi: str | None = Field(None, description="the industry KPI it reads on, from that industry's KPI list, if any")


class XRelation(BaseModel):
    """An economic link stated in the text, e.g. 'TSMC makes NVIDIA's GPUs' -> TSMC supplies NVIDIA."""
    src: str = Field(description="company that supplies / partners / competes")
    dst: str = Field(description="the other company")
    kind: Literal["supplies", "partners_with", "competes_with"]
    quote: str = Field(description="verbatim span stating the link")


class Extraction(BaseModel):
    relevant: bool = Field(description="Is the text investment-relevant for a listed company, its sector, or the macro?")
    claims: list[XClaim] = Field(default_factory=list)
    relations: list[XRelation] = Field(default_factory=list, description="supplier/customer/partner/competitor links stated in the text")


SYSTEM = """You extract investment-relevant evidence for a public-equity research desk that covers every sector \
(GICS: technology, communication services, consumer discretionary and staples, health care, financials, industrials, \
energy, materials, utilities, real estate) plus the macro (rates, inflation, jobs, central banks, trade).

Return claims an analyst could check and use: reported numbers and guidance, prices, volumes, orders and backlog, \
capacity, launches and approvals (FDA, regulators), contracts and deals, litigation and fines, management changes, \
rating/target changes, macro data releases, policy actions, market-implied probabilities, and clearly attributed \
expert views. Skip filler, marketing adjectives, and anything with no bearing on a listed company, a sector or the \
macro. Each claim must stand alone (name its subject) and be backed by a verbatim quote copied exactly from the \
source. Write the claim text in English even when the source is in another language; the quote stays verbatim in the \
source's own language. Tag sectors (GICS) and themes; use layers only for AI-stack claims. Also list economic links \
the text states between companies (who supplies, partners with or competes with whom), each with its verbatim quote. \
Prefer fewer, denser claims; at most 12. If the text has no investment relevance, set relevant=false and return no claims.

Industries, their value chains (stages) and KPIs — tag each claim's industry, stage and KPI from this list:
""" + "\n".join(f"- {i.slug}: stages {' | '.join(i.stages)}; KPIs {', '.join(i.kpis)}" for i in INDUSTRIES)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("“", '"').replace("”", '"')).strip().lower()


def locate(quote: str, text: str) -> int | None:
    """Offset of `quote` in `text` after whitespace/quote normalisation, else None."""
    q = _norm(quote)
    if len(q) < 12:
        return None
    # Map normalised offsets back to the original by normalising incrementally.
    norm_text = _norm(text)
    pos = norm_text.find(q)
    if pos < 0:
        return None
    # Approximate original offset: proportional mapping is good enough for a locator into the body.
    return int(pos * len(text) / max(1, len(norm_text)))


def _chunks(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    parts, i = [], 0
    while i < len(text) and len(parts) < MAX_CHUNKS:
        parts.append(text[i : i + MAX_CHARS])
        i += MAX_CHARS - 500
    return parts


async def extract_item(item: Item, src: Source) -> tuple[list[XClaim], list[XRelation]]:
    text = f"{item.title}\n\n{item.body}".strip()
    out: list[XClaim] = []
    rels: list[XRelation] = []
    for chunk in _chunks(text):
        user = (f"Source: {src.name} ({src.channel}, tier {src.tier or 'U'}). Published {item.published_at.date()}.\n"
                + llm.source_block(chunk, url=item.url, kind=item.kind))
        res = await llm.structured(Extraction, system=SYSTEM, user=user, tier="bulk", effort="low", max_tokens=6000)
        if not res.relevant:
            break
        out += [c for c in res.claims if locate(c.quote, text) is not None]
        rels += [r for r in res.relations if locate(r.quote, text) is not None]
        dropped = len(res.claims) - sum(1 for c in res.claims if locate(c.quote, text) is not None)
        if dropped:
            log.info("item %s: dropped %s claim(s) whose quote is not in the source", item.id, dropped)
    return out, rels


# ---------------------------------------------------------------- the queue: priority, per-channel caps, same-story dedup
CHANNEL_CAP = {"Company news": 2500, "Company news (local)": 600, "Trade press": 1500, "X": 1500, "Reddit": 300,
               "YouTube": 100, "Podcasts": 100}
DEFAULT_CAP = 1000
UNCAPPED = {"Filings & IR", "Regulators", "Macro & central banks", "Prediction markets", "Government & market data"}
_OUTLET = re.compile(r"\s+[-–—|]\s+[^-–—|]{2,60}$")


def story(title: str) -> str:
    """Headline signature: the same story syndicated by many outlets ('Lilly wins FDA nod - Reuters' / '... - CNBC')."""
    t = _OUTLET.sub("", title or "").lower()
    words = sorted({w for w in re.findall(r"[\w$%.]+", t) if len(w) > 2 and w not in _STOP})
    return " ".join(words[:10])


_STOP = set("the and for with from that this its has have will are was were after amid over into says said report "
            "reports new more than about could would what why how".split())


async def _industry(s, c, ids: list[int]) -> tuple[list[str], str | None]:
    """Industries = the named companies' industries (+ the model's tag if valid); stage = the model's stage when it is one
    of that industry's stages, else the first company's default stage."""
    from sqlalchemy import text as sql

    from rejo.industry.chains import LAYER_STAGE

    rows = (await s.execute(sql("SELECT industry, stage FROM entities WHERE id = ANY(:i) AND industry IS NOT NULL"), {"i": ids})).all() if ids else []
    inds = [r[0] for r in rows]
    tag = c.industry if c.industry in BY_SLUG else ("ai-infrastructure" if c.layers and not inds else None)
    if tag and tag not in inds:
        inds = [tag] + inds
    inds = list(dict.fromkeys(inds))
    stage = None
    if inds:
        lead = BY_SLUG[tag or inds[0]]
        if c.stage in lead.stages:
            stage = c.stage
        elif lead.slug == "ai-infrastructure" and c.layers:
            stage = LAYER_STAGE.get(sorted(c.layers)[0])
        else:
            stage = next((r[1] for r in rows if r[0] == lead.slug), None)
    return inds, stage


async def _pick(limit: int) -> list[int]:
    """Highest-priority pending items, respecting each channel's remaining daily cap."""
    from sqlalchemy import text as sql

    async with session() as s:
        used = dict((await s.execute(sql("""SELECT src.channel, count(*) FROM items i JOIN sources src ON src.id = i.source_id
            WHERE i.extracted_at >= date_trunc('day', now()) GROUP BY 1"""))).all())
        rows = (await s.execute(sql("""
            SELECT id, channel, lane, pr FROM (
              SELECT i.id, src.channel, coalesce(src.sector, CASE WHEN 'ai_stack' = ANY(src.themes) THEN 'ai_stack' ELSE 'general' END) lane,
                     (CASE src.tier WHEN 'A' THEN 3 WHEN 'B' THEN 2 WHEN 'C' THEN 1 ELSE 0.5 END)
                   + (CASE WHEN src.channel IN ('Filings & IR','Regulators','Macro & central banks') OR i.kind IN ('filing','regulation') THEN 3 ELSE 0 END)
                   + (CASE WHEN i.published_at > now() - interval '1 day' THEN 2 WHEN i.published_at > now() - interval '3 days' THEN 1 ELSE 0 END)
                   + (CASE WHEN src.sector = ANY(CAST(:lens AS text[])) THEN 1.5 ELSE 0 END) AS pr,
                     i.published_at
              FROM items i JOIN sources src ON src.id = i.source_id
              WHERE i.extract_status = 'pending') x
            ORDER BY row_number() OVER (PARTITION BY lane ORDER BY pr DESC, published_at DESC) <= :per DESC, pr DESC, published_at DESC
            LIMIT :n"""), {"n": limit * 12, "per": limit * 2, "lens": await _lens_sectors(s)})).all()
    # Fair share: round-robin across lanes (a GICS sector, the cross-sector AI-stack sources, general/macro), so one busy
    # sector cannot spend the day's budget; inside a lane, best priority first.
    lanes: dict[str, list] = {}
    for r in rows:
        lanes.setdefault(r[2], []).append(r)
    order = []
    queues = sorted(lanes.values(), key=lambda q: -q[0][3])
    while any(queues):
        for q in queues:
            if q:
                order.append(q.pop(0))
    out, take = [], {}
    for iid, ch, _, _ in order:
        # The caps were sized for a $15 day; a bigger budget buys proportionally more of every channel.
        cap = None if ch in UNCAPPED else int(CHANNEL_CAP.get(ch, DEFAULT_CAP) * max(1.0, settings().llm_daily_budget_usd / 15))
        if cap is not None and used.get(ch, 0) + take.get(ch, 0) >= cap:
            continue
        take[ch] = take.get(ch, 0) + 1
        out.append(iid)
        if len(out) >= limit:
            break
    return out


async def _lens_sectors(s) -> list[str] | None:
    """Sectors of the workspace lens (extraction priority), or None for all."""
    from rejo.api.lens import current

    lens = await current(s)
    return None if lens.all else lens.sector_set


async def _dedupe(rows: list) -> tuple[list, int]:
    """Drop items whose story was already extracted in the last 48h (or appears twice in this batch)."""
    from datetime import timedelta as _td

    from sqlalchemy import text as sql

    sigs = {i.id: story(i.title) for i, _ in rows}
    async with session() as s:
        for i, _ in rows:
            (await s.get(Item, i.id)).story = sigs[i.id]
        await s.commit()
        seen = set((await s.execute(sql("""SELECT story FROM items WHERE story = ANY(:s) AND extract_status IN ('done','skipped')
            AND extracted_at > now() - interval '48 hours'"""), {"s": [x for x in sigs.values() if x]})).scalars().all())
    keep, dup = [], []
    for i, src in rows:
        sig = sigs[i.id]
        if sig and len(sig.split()) >= 4 and src.channel in ("Company news", "Company news (local)", "Trade press") and sig in seen:
            dup.append(i.id)
            continue
        seen.add(sig)
        keep.append((i, src))
    if dup:
        async with session() as s:
            await s.execute(Item.__table__.update().where(Item.id.in_(dup)).values(extract_status="duplicate",
                                                                                   extracted_at=func.now()))
            await s.commit()
    return keep, len(dup)


def _as_of(c: XClaim, fallback: date) -> date:
    if c.as_of:
        try:
            d = date.fromisoformat(c.as_of[:10])
            if d <= fallback:  # a future "as of" is guidance, not a fact date: keep publication date
                return d
        except ValueError:
            pass
    return fallback


STALE_DAYS = 7          # a headline nobody extracted within a week is history, not news
STALE_PRIMARY_DAYS = 30


async def tidy_queue() -> dict[str, int]:
    """Keep the extraction queue honest. Inflow (every company's news, every few minutes) is far above what the daily
    LLM budget can read, so without this the queue only grows and "waiting" stops meaning anything.
    - prediction markets: only the newest pending snapshot per market matters; older ones are 'superseded'.
    - articles still pending a week after publication (filings and regulators: 30 days) become 'stale'.
    Nothing is deleted: set extract_status back to 'pending' to bring an item back."""
    from sqlalchemy import text as sql

    async with session() as s:
        sup = (await s.execute(sql("""
            UPDATE items i SET extract_status = 'superseded' FROM (
              SELECT id, row_number() OVER (PARTITION BY source_id, meta->>'market_id' ORDER BY published_at DESC, id DESC) rn
              FROM items WHERE extract_status = 'pending' AND kind = 'market') x
            WHERE i.id = x.id AND x.rn > 1"""))).rowcount
        stale = (await s.execute(sql("""
            UPDATE items i SET extract_status = 'stale' FROM sources src
            WHERE src.id = i.source_id AND i.extract_status = 'pending' AND i.kind <> 'market'
              AND i.published_at < now() - make_interval(days => CASE
                    WHEN i.kind IN ('filing', 'regulation') OR src.channel IN ('Filings & IR', 'Regulators') THEN CAST(:p AS int) ELSE CAST(:d AS int) END)"""),
            {"d": STALE_DAYS, "p": STALE_PRIMARY_DAYS})).rowcount
        await s.commit()
    return {"superseded_markets": sup, "stale": stale}


async def extract_markets(limit: int = 500) -> int:
    """Market snapshots need no model call, so they never wait behind the LLM budget."""
    async with session() as s:
        rows = (await s.execute(select(Item, Source).join(Source, Source.id == Item.source_id)
                                .where(Item.extract_status == "pending", Item.kind == "market").limit(limit))).all()
    lock = asyncio.Lock()
    for item, src in rows:
        await _market_claim(item, src, lock)
    return len(rows)


async def extract_pending(limit: int = 200, concurrency: int = 8) -> dict[str, int]:
    """Extract claims from pending items, newest first. Returns counts."""
    async with session() as s:
        # Claim the batch atomically so concurrent workers (batch + realtime) never pay for the same item twice.
        want = await _pick(limit)
        picked = select(Item.id).where(Item.id.in_(want), Item.extract_status == "pending").with_for_update(skip_locked=True)
        ids = (await s.execute(Item.__table__.update().where(Item.id.in_(picked.scalar_subquery()))
                               .values(extract_status="working").returning(Item.id))).scalars().all() if want else []
        await s.commit()
        rows = (await s.execute(select(Item, Source).join(Source, Source.id == Item.source_id)
                                .where(Item.id.in_(ids)).order_by(Item.published_at.desc()))).all() if ids else []
        gate = await load_gate(s)
    rows, n_dup = await _dedupe(rows)
    sem = asyncio.Semaphore(concurrency)
    stop = asyncio.Event()
    write_lock = asyncio.Lock()  # entity creation must be serial or two items mint the same entity twice
    stats = {"items": len(rows) + n_dup, "claims": 0, "irrelevant": 0, "gated": 0, "duplicates": n_dup, "relations": 0,
             "errors": 0, "budget_stop": False}

    async def one(item: Item, src: Source) -> None:
        async with sem:
            if stop.is_set():
                await _mark(item.id, "pending")  # budget hit: hand it back for tomorrow
                return
            if item.kind == "market":
                await _market_claim(item, src, write_lock)
                stats["claims"] += 1
                return
            if not gate(item, src):
                stats["gated"] += 1
                await _mark(item.id, "skipped")
                return
            try:
                claims, rels = await extract_item(item, src)
            except llm.BudgetExceeded:
                stop.set()
                stats["budget_stop"] = True
                await _mark(item.id, "pending")  # stays pending for tomorrow's budget
                return
            except llm.LLMError as exc:
                log.warning("extract item %s: %s", item.id, exc)
                stats["errors"] += 1
                await _mark(item.id, "error")
                return
            text = f"{item.title}\n\n{item.body}"
            async with write_lock, session() as s:
                res = Resolver(s)
                for c in claims:
                    ids = [i for e in c.entities if (i := await res.resolve(e.name, e.kind, e.ticker))]
                    inds, stage = await _industry(s, c, ids)
                    d = _as_of(c, item.published_at.date())
                    mkey, mperiod = canonical(c.metric)
                    spoken = _spoken(item, c.quote, locate(c.quote, text) or 0)
                    s.add(Claim(**spoken,
                        item_id=item.id, source_id=src.id, text=c.text, quote=c.quote,
                        quote_start=locate(c.quote, text) or 0, entities=[e.name for e in c.entities],
                        entity_ids=sorted(set(ids)), metric=c.metric, metric_key=mkey, metric_period=mperiod,
                        value=c.value, unit=c.unit,
                        direction=c.direction, as_of=d, evidence_class=c.evidence_class,
                        layers=sorted(set(c.layers) | set(src.layers or [])), valid_from=d,
                        sectors=sorted(set(c.sectors) | ({src.sector} if src.sector else set())),
                        themes=sorted(set(c.themes) | ({"ai_stack"} if c.layers else set())),
                        industries=inds, stage=stage, kpi=(c.kpi or None) if c.kpi and inds and c.kpi in BY_SLUG[inds[0]].kpis else None,
                    ))
                stats["relations"] += await _links(s, res, rels)
                it = await s.get(Item, item.id)
                it.extract_status = "done" if claims else "skipped"
                it.extracted_at = func.now()
                await s.commit()
            stats["claims"] += len(claims)
            stats["irrelevant"] += 0 if claims else 1

    await asyncio.gather(*(one(i, s) for i, s in rows))
    return stats


def _spoken(item: Item, quote: str, offset: int) -> dict:
    """Transcripts and episodes: who said it and when. What was said is kept verbatim; the claim is typed
    `attributed` because a transcript proves the statement, not its content (rejo/harness)."""
    if item.kind not in ("transcript", "episode", "video"):
        return {}
    out = {"original_text": quote, "claim_type": "attributed"}
    if item.kind == "transcript":
        from rejo.harness.transcripts import locate_segment

        start, end, speaker = locate_segment(item.meta or {}, max(0, offset - len(item.title) - 2))
        out.update(start_s=start, end_s=end, speaker=speaker)
    return out


async def _mark(item_id: int, status: str) -> None:
    async with session() as s:
        it = await s.get(Item, item_id)
        it.extract_status = status
        if status in ("done", "skipped", "error"):
            it.extracted_at = func.now()
        await s.commit()


async def _links(s, res: Resolver, rels: list[XRelation]) -> int:
    """Stated economic links -> entity_links (origin 'extracted'); only between companies we can resolve."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from rejo.db import EntityLink

    n = 0
    for r in rels:
        a, b = await res.resolve(r.src, "company"), await res.resolve(r.dst, "company")
        if not a or not b or a == b:
            continue
        kind = {"supplies": "supplier_of", "partners_with": "partner_of", "competes_with": "competitor_of"}[r.kind]
        pairs = [(a, b)] if kind == "supplier_of" else [(a, b), (b, a)]
        for x, y in pairs:
            # A link the model had only proposed becomes 'extracted' once a source states it.
            q = await s.execute(pg_insert(EntityLink).values(src=x, dst=y, kind=kind, weight=0.5, origin="extracted",
                                                             note=r.quote[:200]).on_conflict_do_update(
                constraint="uq_entity_link", set_={"origin": "extracted", "note": r.quote[:200]},
                where=text("entity_links.origin = 'proposed'")))
            n += q.rowcount or 0
        # The pair's note is rewritten with the newly stated link (a new link gets its note row on the next notes tick).
        await s.execute(text("""UPDATE notes SET dirty = true, dirty_since = coalesce(dirty_since, now())
            WHERE kind = 'edge' AND ((src_id = :a AND dst_id = :b) OR (src_id = :b AND dst_id = :a))"""), {"a": a, "b": b})
    return n


async def _market_claim(item: Item, src: Source, write_lock: asyncio.Lock) -> None:
    """A prediction-market snapshot is already a structured fact: no model call.
    metric = market_prob, value = implied probability; entities = aliases found in the title."""
    from sqlalchemy import select as _select

    from rejo.db import EntityAlias

    prob = (item.meta or {}).get("prob")
    title = item.title.split(" — ")[0]
    async with write_lock, session() as s:
        aliases = (await s.execute(_select(EntityAlias.alias, EntityAlias.entity_id))).all()
        low = f" {re.sub(r'[^a-z0-9]+', ' ', title.lower())} "
        ids = sorted({i for a, i in aliases if len(a) > 2 and f" {a} " in low})
        s.add(Claim(
            item_id=item.id, source_id=src.id, text=item.body, quote=item.body, quote_start=0,
            entities=[], entity_ids=ids, metric="market_prob", metric_key="market_prob", value=prob, unit="probability",
            as_of=item.published_at.date(), evidence_class="signal",
            layers=list(src.layers or []), valid_from=item.published_at.date(),
        ))
        (await s.get(Item, item.id)).extract_status = "done"
        await s.commit()

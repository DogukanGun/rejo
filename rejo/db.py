"""The whole data model, and the one way to reach the database (async SQLAlchemy).

Layers, borrowed from dragonfly-brain's discipline:
  sources   what we watch, and how each is reached (resolved access point)
  items     raw, write-once captures, keyed by content hash (re-fetching is idempotent)
  claims    atomic, cited statements extracted from items; never edited, only superseded
  theses    versioned; a revision is a new row and the old one points at it
  falsifiers / thesis_events   the monitoring loop
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from functools import lru_cache

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from rejo.config import settings

EMBED_DIMS = 3072


class Base(DeclarativeBase):
    pass


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sheet source_id, or derived
    name: Mapped[str] = mapped_column(Text)
    segment: Mapped[str | None] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    layers: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    sector: Mapped[str | None] = mapped_column(Text)                    # GICS sector it covers, if one
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    tier: Mapped[str | None] = mapped_column(String(4))      # A/B/C/U/X (prior, not a filter)
    relevant: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(Text)
    status_sheet: Mapped[str | None] = mapped_column(Text)
    listed_in: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)  # channel-specific sheet columns

    # Resolution: the machine access point found for this source.
    access_method: Mapped[str | None] = mapped_column(Text, index=True)  # rss, wordpress, substack, ...
    endpoint: Mapped[str | None] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    auth: Mapped[str | None] = mapped_column(Text)            # env var it needs, if any
    resolve_status: Mapped[str] = mapped_column(Text, default="unresolved", index=True)
    # unresolved | resolved | needs_credential | licensed | manual | dead
    resolve_note: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    # Live polling (rejo/feeds): HTTP validators per URL, WebSub subscription, and the source's own cadence.
    feed_state: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    poll_seconds: Mapped[int | None] = mapped_column(Integer)
    next_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    misses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class FetchRun(Base):
    __tablename__ = "fetch_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = _now()
    status: Mapped[str] = mapped_column(Text)  # ok | empty | error | skipped
    n_items: Mapped[int] = mapped_column(Integer, default=0)
    n_new: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text, default="article")  # article, post, video, filing, market, dataset
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fetched_at: Mapped[datetime] = _now()
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    extract_status: Mapped[str] = mapped_column(Text, default="pending", index=True)  # pending|done|skipped|error|duplicate
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    story: Mapped[str | None] = mapped_column(Text, index=True)   # headline signature: same story from many outlets
    embedding = mapped_column(HALFVEC(EMBED_DIMS), nullable=True)
    tsv = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title,'') || ' ' || left(coalesce(body,''), 200000))", persisted=True),
    )

    __table_args__ = (Index("ix_items_tsv", "tsv", postgresql_using="gin"),)


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)  # company, person, technology, product, market, place
    name: Mapped[str] = mapped_column(Text)
    ticker: Mapped[str | None] = mapped_column(Text, unique=True)
    cik: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)   # summary, industry, website, indices, logo
    sector: Mapped[str | None] = mapped_column(Text, index=True)        # GICS sector
    sub_industry: Mapped[str | None] = mapped_column(Text)              # GICS sub-industry
    industry: Mapped[str | None] = mapped_column(Text, index=True)      # rejo industry slug (rejo/industry/chains.py)
    stage: Mapped[str | None] = mapped_column(Text)                     # default value-chain stage
    country: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(Text)                    # company website, for logos
    market_cap: Mapped[float | None] = mapped_column(Float)
    in_universe: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)


class EntityAlias(Base):
    __tablename__ = "entity_aliases"

    alias: Mapped[str] = mapped_column(Text, primary_key=True)  # lower-cased
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    rule: Mapped[str] = mapped_column(Text, default="seed")  # how this alias was established


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)               # verbatim span from the item: the locator
    quote_start: Mapped[int] = mapped_column(Integer)      # char offset in title+"\n\n"+body
    entities: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    entity_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    metric: Mapped[str | None] = mapped_column(Text, index=True)
    metric_key: Mapped[str | None] = mapped_column(Text, index=True)     # canonical metric (evidence/metrics.py)
    metric_period: Mapped[str | None] = mapped_column(Text)              # qoq | yoy | mom | None
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(Text)
    direction: Mapped[str | None] = mapped_column(Text)    # up | down | flat | None
    as_of: Mapped[date] = mapped_column(Date, index=True)
    evidence_class: Mapped[str] = mapped_column(Text)      # factual | signal | opinion
    layers: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    sectors: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")   # GICS sectors it bears on
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")    # ai_stack, energy_transition, ...
    industries: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")  # industry slugs
    stage: Mapped[str | None] = mapped_column(Text)            # value-chain stage within its industry
    kpi: Mapped[str | None] = mapped_column(Text)              # industry KPI it reads on, if any

    # Deterministic score (evidence/score.py); every component kept so the decision is explainable.
    score: Mapped[float | None] = mapped_column(Float, index=True)
    decision: Mapped[str | None] = mapped_column(Text, index=True)  # discard | monitor | investigate | act
    score_parts: Mapped[dict] = mapped_column(JSONB, default=dict)

    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("claims.id"))
    monitored: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    # Truth machine (rejo/truth): verified | single_source | contradicted | unverified | stale
    status: Mapped[str | None] = mapped_column(Text, index=True)
    status_note: Mapped[str | None] = mapped_column(Text)
    verified_value: Mapped[float | None] = mapped_column(Float)   # value after scale normalisation, when verified
    relevance: Mapped[float | None] = mapped_column(Float)        # 0..1 relevance to the AI stack / your coverage
    # Evidence harness (rejo/harness): what was said vs whether it is true.
    original_text: Mapped[str | None] = mapped_column(Text)        # the sentence as spoken/written, before rewriting
    speaker: Mapped[str | None] = mapped_column(Text)              # who said it (transcripts, interviews)
    start_s: Mapped[float | None] = mapped_column(Float)           # transcript position, seconds
    end_s: Mapped[float | None] = mapped_column(Float)
    claim_type: Mapped[str | None] = mapped_column(Text)           # past_fact | attributed | forecast | opinion | causal
    period: Mapped[str | None] = mapped_column(Text)               # fiscal period it is about, e.g. FY25Q3
    verdict: Mapped[str | None] = mapped_column(Text, index=True)  # latest verification verdict
    verification_id: Mapped[int | None] = mapped_column(BigInteger)
    gate: Mapped[str | None] = mapped_column(Text, index=True)     # primary | staged | promoted | blocked
    created_at: Mapped[datetime] = _now()
    embedding = mapped_column(HALFVEC(EMBED_DIMS), nullable=True)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text || ' ' || quote)", persisted=True))

    __table_args__ = (Index("ix_claims_tsv", "tsv", postgresql_using="gin"),
                      Index("ix_claims_entity_ids", "entity_ids", postgresql_using="gin"))


class Thesis(Base):
    __tablename__ = "theses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lineage_id: Mapped[int | None] = mapped_column(Integer, index=True)  # id of version 1
    version: Mapped[int] = mapped_column(Integer, default=1)
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("theses.id"))
    question: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    claim: Mapped[str] = mapped_column(Text, default="")
    stance: Mapped[str | None] = mapped_column(Text)  # long | short | neutral
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(Text, default="draft")  # draft|active|needs_review|killed|superseded|failed
    body: Mapped[dict] = mapped_column(JSONB, default=dict)      # full structured thesis + audit
    priced_in: Mapped[dict] = mapped_column(JSONB, default=dict)
    as_of: Mapped[date | None] = mapped_column(Date)            # evidence cutoff (blind replay)
    # Belief ledger: probability the thesis is right by `horizon`; prior is the frozen starting point.
    p: Mapped[float | None] = mapped_column(Float)
    p_prior: Mapped[float | None] = mapped_column(Float)
    horizon: Mapped[date | None] = mapped_column(Date)
    author: Mapped[str] = mapped_column(Text, default="rejo")
    # Workspace: a private thesis belongs to one user; a house thesis (written by rejo itself) is visible to all,
    # read-only, and can be forked. user_id 0 = the owner workspace.
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)
    org_id: Mapped[int | None] = mapped_column(Integer, index=True)      # the company it belongs to (None for house)
    visibility: Mapped[str] = mapped_column(Text, default="private", server_default="private")   # private | org | house
    # The outcome the probability is about. Without one, p is a research assessment, not a calibrated probability.
    outcome: Mapped[str | None] = mapped_column(Text)              # "resolves YES if ..."
    resolution_metric: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Pillar(Base):
    """A sub-belief the thesis depends on. Each moves with evidence; the thesis aggregates them."""

    __tablename__ = "pillars"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    p_prior: Mapped[float] = mapped_column(Float)
    p: Mapped[float] = mapped_column(Float)
    entity_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    metric_key: Mapped[str | None] = mapped_column(Text)


class BeliefUpdate(Base):
    """One piece of evidence moving one pillar (or the thesis directly, for kill facts). Never edited: the time machine."""

    __tablename__ = "belief_updates"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    pillar_id: Mapped[int | None] = mapped_column(ForeignKey("pillars.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    direction: Mapped[int] = mapped_column(Integer)          # +1 supports, -1 contradicts
    log_lr: Mapped[float] = mapped_column(Float)              # signed, capped
    p_before: Mapped[float] = mapped_column(Float)
    p_after: Mapped[float] = mapped_column(Float)
    thesis_p_before: Mapped[float] = mapped_column(Float)
    thesis_p_after: Mapped[float] = mapped_column(Float)
    rationale: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text, default="evidence")  # evidence | kill_fact | ripple
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("thesis_id", "pillar_id", "claim_id", "source", name="uq_belief_update"),)


class Decision(Base):
    """What the human did, with the belief at the time — the raw material for idea P&L and sell discipline."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(Text)                # open | add | trim | close | pass
    ticker: Mapped[str | None] = mapped_column(Text)
    side: Mapped[str] = mapped_column(Text, default="long")  # long | short
    size_pct: Mapped[float | None] = mapped_column(Float)    # % of book after the action
    price: Mapped[float | None] = mapped_column(Float)
    p_at: Mapped[float | None] = mapped_column(Float)
    author: Mapped[str] = mapped_column(Text, default="me")
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)
    created_at: Mapped[datetime] = _now()


class Resolution(Base):
    __tablename__ = "resolutions"

    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), primary_key=True)
    outcome: Mapped[str] = mapped_column(Text)               # right | wrong | partial
    y: Mapped[float] = mapped_column(Float)                  # 1, 0, 0.5
    p_initial: Mapped[float | None] = mapped_column(Float)
    p_final: Mapped[float | None] = mapped_column(Float)
    brier: Mapped[float | None] = mapped_column(Float)
    author: Mapped[str] = mapped_column(Text, default="rejo")
    postmortem: Mapped[dict] = mapped_column(JSONB, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    resolved_at: Mapped[datetime] = _now()


class ThesisClaim(Base):
    __tablename__ = "thesis_claims"

    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)  # support | counter | context
    note: Mapped[str | None] = mapped_column(Text)


class Falsifier(Base):
    __tablename__ = "falsifiers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text)
    entities: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    entity_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    metric: Mapped[str | None] = mapped_column(Text)
    comparator: Mapped[str | None] = mapped_column(Text)  # < <= > >= == or None (qualitative)
    threshold: Mapped[float | None] = mapped_column(Float)
    effect: Mapped[str] = mapped_column(Text, default="kill_risk")  # kill_risk | revise | strengthen
    status: Mapped[str] = mapped_column(Text, default="open", index=True)  # open | triggered | retired
    embedding = mapped_column(HALFVEC(EMBED_DIMS), nullable=True)


class ThesisEvent(Base):
    __tablename__ = "thesis_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    falsifier_id: Mapped[int | None] = mapped_column(ForeignKey("falsifiers.id", ondelete="SET NULL"))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(Text)  # kill_risk | revise | strengthen | created | revised
    match: Mapped[str | None] = mapped_column(Text)  # rule that matched: metric | entity+text | vector
    detail: Mapped[str] = mapped_column(Text, default="")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("falsifier_id", "claim_id", name="uq_event_falsifier_claim"),)


class ReviewItem(Base):
    __tablename__ = "review_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)  # entity_merge | thesis | source
    ref: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(Text, default="open", index=True)
    created_at: Mapped[datetime] = _now()


class LLMCall(Base):
    """Audit trail of every model call: what was asked (hash), what came back, cost. Also the determinism cache."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = _now()
    model: Mapped[str] = mapped_column(Text)
    tier: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)          # output schema name
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    output_hash: Mapped[str | None] = mapped_column(String(64))
    output: Mapped[dict | None] = mapped_column(JSONB)
    usd: Mapped[float] = mapped_column(Float, default=0.0)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(Integer)   # who asked (None = background job)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    job_id: Mapped[int | None] = mapped_column(BigInteger, index=True)   # harness job that made the call


class Contradiction(Base):
    """Two claims about the same entity + metric + period that disagree."""

    __tablename__ = "contradictions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    claim_a: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    claim_b: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)              # value | direction
    detail: Mapped[str] = mapped_column(Text, default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("claim_a", "claim_b", name="uq_contradiction_pair"),)


class SourceReliability(Base):
    """Learned from outcomes: how often a source's claims were later corroborated vs contradicted."""

    __tablename__ = "source_reliability"

    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True)
    corroborated: Mapped[int] = mapped_column(Integer, default=0)
    contradicted: Mapped[int] = mapped_column(Integer, default=0)
    unverified: Mapped[int] = mapped_column(Integer, default=0)
    reliability: Mapped[float] = mapped_column(Float, default=0.5)   # Beta(1,1) posterior mean
    updated_at: Mapped[datetime] = _now()


class EntityLink(Base):
    """Economic link between two entities (supplier/customer/competitor/partner/peer). Directed: src -> dst."""

    __tablename__ = "entity_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    src: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    dst: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)        # supplier_of | customer_of | competitor_of | partner_of | peer
    weight: Mapped[float] = mapped_column(Float, default=0.5)
    origin: Mapped[str] = mapped_column(Text)      # seed | extracted | co_mention
    evidence_claim_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    # Relationship quality: who stated it, and when we last saw it stated. Inferred links are never contracts.
    disclosure: Mapped[str | None] = mapped_column(Text)   # direct | reverse | third_party | inferred | curated
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_verified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disputed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    __table_args__ = (UniqueConstraint("src", "dst", "kind", name="uq_entity_link"),)


class Ripple(Base):
    """Read-across: evidence about one entity, propagated to a linked entity with an expected sign and lag."""

    __tablename__ = "ripples"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    from_entity: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    to_entity: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("entity_links.id", ondelete="CASCADE"))
    sign: Mapped[int] = mapped_column(Integer)     # +1 good for to_entity, -1 bad, 0 ambiguous
    strength: Mapped[float] = mapped_column(Float)
    lag_days: Mapped[int | None] = mapped_column(Integer)
    lag_corr: Mapped[float | None] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("claim_id", "to_entity", "link_id", name="uq_ripple"),)


class LeadLag(Base):
    __tablename__ = "lead_lag"

    leader: Mapped[str] = mapped_column(Text, primary_key=True)    # ticker
    follower: Mapped[str] = mapped_column(Text, primary_key=True)
    best_lag: Mapped[int] = mapped_column(Integer)                 # trading days
    corr: Mapped[float] = mapped_column(Float)
    corr_lag0: Mapped[float] = mapped_column(Float)
    n: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = _now()


class FilingDiff(Base):
    """Lazy-prices monitor: how much a company's risk-factor / MD&A language changed vs the prior filing."""

    __tablename__ = "filing_diffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(Text, index=True)
    section: Mapped[str] = mapped_column(Text)       # risk_factors | mdna
    form: Mapped[str] = mapped_column(Text)
    accession: Mapped[str] = mapped_column(Text)
    prev_accession: Mapped[str] = mapped_column(Text)
    filed: Mapped[date] = mapped_column(Date)
    prev_filed: Mapped[date] = mapped_column(Date)
    similarity: Mapped[float] = mapped_column(Float)
    added: Mapped[list] = mapped_column(JSONB, default=list)
    removed: Mapped[list] = mapped_column(JSONB, default=list)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("accession", "section", name="uq_filing_diff"),)


class Brief(Base):
    __tablename__ = "briefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = _now()
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    budget_min: Mapped[int] = mapped_column(Integer)
    used_sec: Mapped[int] = mapped_column(Integer, default=0)
    candidates: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)


class BriefItem(Base):
    __tablename__ = "brief_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    brief_id: Mapped[int] = mapped_column(ForeignKey("briefs.id", ondelete="CASCADE"), index=True)
    rank: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)        # belief | kill_fact | ripple | contradiction | filing | alert | earnings | claim
    ref: Mapped[str] = mapped_column(Text)         # e.g. "claim:123", "thesis:1"
    impact: Mapped[float] = mapped_column(Float)
    seconds: Mapped[int] = mapped_column(Integer)
    headline: Mapped[str] = mapped_column(Text)
    why: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    feedback: Mapped[str | None] = mapped_column(Text)   # useful | noise | read


class Fundamental(Base):
    """One reported number: a quarter's revenue, a margin, capex. From SEC XBRL (primary) or market data."""

    __tablename__ = "fundamentals"
    __table_args__ = (UniqueConstraint("ticker", "metric_key", "period", "period_end", name="uq_fundamental"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    ticker: Mapped[str] = mapped_column(Text)
    metric_key: Mapped[str] = mapped_column(Text)      # revenue | gross_margin | revenue_growth | capex | ...
    period_end: Mapped[date] = mapped_column(Date)
    period: Mapped[str] = mapped_column(Text)          # Q (3 months) | FY | I (instant)
    fiscal: Mapped[str | None] = mapped_column(Text)   # e.g. FY2027 Q2
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(Text)            # USD | ratio | USD/share | TWD ...
    source: Mapped[str] = mapped_column(Text)          # sec-xbrl | yfinance | derived
    filed: Mapped[date | None] = mapped_column(Date)
    accn: Mapped[str | None] = mapped_column(Text)
    claim_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _now()


class MarketSnapshot(Base):
    """Daily valuation, consensus, estimate revisions, targets and positioning for a ticker."""

    __tablename__ = "market_snapshots"
    __table_args__ = (UniqueConstraint("ticker", "day", name="uq_market_snapshot"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker: Mapped[str] = mapped_column(Text)
    day: Mapped[date] = mapped_column(Date)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _now()

class PriceDaily(Base):
    """Daily close per ticker (the universe), so moves and sparklines never wait on a live market-data call."""

    __tablename__ = "price_daily"

    ticker: Mapped[str] = mapped_column(Text, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)

class Note(Base):
    """A living Markdown note about a company (kind=entity) or a connection between two (kind=edge).
    The file under data/notes/ is the readable copy; this row tracks freshness, version and receipts."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)                     # entity | edge
    key: Mapped[str] = mapped_column(Text, unique=True)         # entity:12 | edge:3:7:supplier_of (src<dst unless directed)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    src_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    dst_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    link_kind: Mapped[str | None] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    content_hash: Mapped[str | None] = mapped_column(Text)
    headline: Mapped[str | None] = mapped_column(Text)
    basis: Mapped[str | None] = mapped_column(Text)             # evidence | structural
    evidence_claim_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    priority: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    dirty: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    dirty_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    created_at: Mapped[datetime] = _now()


class NoteVersion(Base):
    __tablename__ = "note_versions"
    __table_args__ = (UniqueConstraint("note_id", "version", name="uq_note_version"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    markdown: Mapped[str] = mapped_column(Text)
    changed: Mapped[dict] = mapped_column(JSONB, default=dict)   # what changed vs the previous version
    created_at: Mapped[datetime] = _now()

class AutoCandidate(Base):
    """A topic rejo is watching for enough evidence to write a thesis on, and what happened to it."""

    __tablename__ = "autothesis_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_key: Mapped[str] = mapped_column(Text, unique=True)   # entity:12 | metric:12:arr | ripple:12
    kind: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    entity_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    metric_key: Mapped[str | None] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    stats: Mapped[dict] = mapped_column(JSONB, default=dict)
    claim_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    state: Mapped[str] = mapped_column(Text, default="watching")  # watching|ready|covered|revise|built|skipped|dismissed
    reason: Mapped[str | None] = mapped_column(Text)
    thesis_id: Mapped[int | None] = mapped_column(ForeignKey("theses.id", ondelete="SET NULL"))
    muted_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class Watchlist(Base):
    __tablename__ = "watchlists"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_watchlist_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class WatchlistEntity(Base):
    __tablename__ = "watchlist_entities"

    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True)


class SavedSearch(Base):
    """An Evidence filter set. With alert=True the realtime processor evaluates it on every claim.new."""

    __tablename__ = "saved_searches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    name: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSONB, default=dict)   # same keys as GET /claims filters
    alert: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_claim_id: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = _now()


class AlertHit(Base):
    __tablename__ = "alert_hits"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    search_id: Mapped[int] = mapped_column(ForeignKey("saved_searches.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"))
    read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("search_id", "claim_id", name="uq_alert_search_claim"),)


class Grid(Base):
    """Entities (rows, from a watchlist) x questions (columns). Cells are cited claims."""

    __tablename__ = "grids"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    watchlist_id: Mapped[int | None] = mapped_column(ForeignKey("watchlists.id", ondelete="SET NULL"))
    entity_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)  # used when no watchlist
    questions: Mapped[list] = mapped_column(JSONB, default=list)                  # [{"q": str, "metric": str|None}]
    created_at: Mapped[datetime] = _now()


class GridCell(Base):
    __tablename__ = "grid_cells"

    grid_id: Mapped[int] = mapped_column(ForeignKey("grids.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True)
    question_idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[str] = mapped_column(Text, default="retrieval")  # retrieval | llm
    usd: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = _now()


class Spend(Base):
    """Daily paid-API spend, from the provider's own reported cost. Budgets are enforced against it."""

    __tablename__ = "spend"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    category: Mapped[str] = mapped_column(Text, primary_key=True)  # x_search | llm_bulk | llm_reason | llm_audit
    usd: Mapped[float] = mapped_column(Float, default=0.0)
    calls: Mapped[int] = mapped_column(Integer, default=0)


ENTITY_DAILY_SQL = """
CREATE OR REPLACE VIEW entity_daily AS
SELECT e.entity_id, c.as_of AS day,
       count(*)                                         AS n,
       count(*) FILTER (WHERE c.decision = 'act')         AS n_act,
       count(*) FILTER (WHERE c.decision = 'investigate') AS n_inv,
       count(*) FILTER (WHERE c.direction = 'up')         AS n_up,
       count(*) FILTER (WHERE c.direction = 'down')       AS n_down,
       count(DISTINCT c.source_id)                        AS n_sources
FROM claims c CROSS JOIN LATERAL unnest(c.entity_ids) AS e(entity_id)
WHERE c.superseded_by IS NULL AND coalesce(c.decision, '') <> 'discard'
GROUP BY e.entity_id, c.as_of
"""


@lru_cache
def engine():
    return create_async_engine(settings().database_url, pool_size=settings().db_pool_size,
                               max_overflow=settings().db_max_overflow, pool_pre_ping=True)


@lru_cache
def _sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine(), expire_on_commit=False)


@asynccontextmanager
async def session() -> AsyncIterator[AsyncSession]:
    async with _sessionmaker()() as s:
        yield s


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency."""
    async with _sessionmaker()() as s:
        yield s


class ChannelCheck(Base):
    """Chain-implied estimate of a company's next quarter (from its suppliers/customers/peers) against consensus.
    One row per company, calendar quarter and as-of day; `actual`/`error` are filled once the quarter is reported."""

    __tablename__ = "channel_checks"
    __table_args__ = (UniqueConstraint("entity_id", "quarter", "as_of", name="uq_channel_check"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    ticker: Mapped[str] = mapped_column(Text)
    as_of: Mapped[date] = mapped_column(Date)
    quarter: Mapped[str] = mapped_column(Text)                  # calendar quarter, e.g. 2026Q3
    base: Mapped[float | None] = mapped_column(Float)           # same quarter a year earlier (revenue)
    implied: Mapped[float | None] = mapped_column(Float)
    implied_growth: Mapped[float | None] = mapped_column(Float)
    lo: Mapped[float | None] = mapped_column(Float)
    hi: Mapped[float | None] = mapped_column(Float)
    consensus: Mapped[float | None] = mapped_column(Float)
    gap: Mapped[float | None] = mapped_column(Float)            # implied / consensus - 1
    z: Mapped[float | None] = mapped_column(Float)              # gap in units of the model's backtest error
    nudge: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    drivers: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    signals: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    backtest: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(Text, default="ok", server_default="ok")   # ok | no_signal
    actual: Mapped[float | None] = mapped_column(Float)
    error: Mapped[float | None] = mapped_column(Float)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class EarningsPrep(Base):
    """Earnings prep sheet (stage pre/day) and post-mortem (stage post) for one print."""

    __tablename__ = "earnings_preps"
    __table_args__ = (UniqueConstraint("entity_id", "report_date", "stage", name="uq_earnings_prep"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    ticker: Mapped[str] = mapped_column(Text)
    report_date: Mapped[date] = mapped_column(Date)
    stage: Mapped[str] = mapped_column(Text)                    # pre | day | post
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    memo: Mapped[dict | None] = mapped_column(JSONB)
    usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class UserPref(Base):
    """Local single-user preferences, e.g. key 'lens' = the industries the workspace is scoped to."""

    __tablename__ = "user_prefs"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=0, server_default="0")
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = _now()


class SupplyRelation(Base):
    """A researched business relationship: `supplier_id` sells to (or makes for / distributes for) `buyer_id`.
    Every relation carries its receipts; only 'verified' ones (name found on the fetched source) feed the graph."""

    __tablename__ = "supply_relations"
    __table_args__ = (UniqueConstraint("buyer_id", "supplier_id", "relation", name="uq_supply_relation"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    relation: Mapped[str] = mapped_column(Text)        # supplier | co_manufacturer | distributor | licensor | jv | service
    category: Mapped[str | None] = mapped_column(Text)  # ingredients | packaging | equipment | logistics | ...
    what: Mapped[str | None] = mapped_column(Text)
    tier: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    importance: Mapped[str] = mapped_column(Text, default="unknown", server_default="unknown")  # sole | major | minor | unknown
    share: Mapped[float | None] = mapped_column(Float)
    shipments: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(Text, default="unverified", server_default="unverified")
    first_seen: Mapped[datetime] = _now()
    last_verified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who disclosed it: the buyer (direct), the supplier (reverse), someone else (third_party), or nobody (inferred).
    disclosure: Mapped[str | None] = mapped_column(Text)
    disclosed_by: Mapped[int | None] = mapped_column(Integer)      # entity whose own document states it
    source_date: Mapped[date | None] = mapped_column(Date)         # date of the stating document
    effective_from: Mapped[date | None] = mapped_column(Date)      # when the relationship started, if stated
    effective_to: Mapped[date | None] = mapped_column(Date)


class ResearchRun(Base):
    __tablename__ = "research_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    tier: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    stats: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(Text, default="running", server_default="running")
    error: Mapped[str | None] = mapped_column(Text)


class EarningsHistory(Base):
    """Past and scheduled earnings prints; reaction_day = the first trading day the market can react."""

    __tablename__ = "earnings_history"

    ticker: Mapped[str] = mapped_column(Text, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    reaction_day: Mapped[date] = mapped_column(Date, index=True)
    eps_est: Mapped[float | None] = mapped_column(Float)
    eps_actual: Mapped[float | None] = mapped_column(Float)
    surprise: Mapped[float | None] = mapped_column(Float)


class TransmissionEvent(Base):
    """Something happened at one company (a print, guidance, distress, a big move) that should travel along its links."""

    __tablename__ = "transmission_events"
    __table_args__ = (UniqueConstraint("entity_id", "day", "kind", name="uq_transmission_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(Text)        # earnings | claim | move
    nature: Mapped[str] = mapped_column(Text)      # demand | supply | share | general
    shock: Mapped[float] = mapped_column(Float)    # source abnormal return (signed), or claim-implied size
    direction: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    claim_id: Mapped[int | None] = mapped_column(BigInteger)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = _now()


class TransmissionImpact(Base):
    """What one event should do to one linked company, what it has done so far, and the gap left."""

    __tablename__ = "transmission_impacts"
    __table_args__ = (UniqueConstraint("event_id", "target_id", name="uq_transmission_impact"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("transmission_events.id", ondelete="CASCADE"))
    target_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    exposure: Mapped[float] = mapped_column(Float)
    hops: Mapped[int] = mapped_column(Integer)
    link_class: Mapped[str] = mapped_column(Text)
    paths: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    expected: Mapped[float | None] = mapped_column(Float)
    expected_drift: Mapped[float | None] = mapped_column(Float)
    realized: Mapped[float | None] = mapped_column(Float)
    gap: Mapped[float | None] = mapped_column(Float)
    gap_z: Mapped[float | None] = mapped_column(Float)
    consensus_rev: Mapped[float | None] = mapped_column(Float)
    next_report: Mapped[date | None] = mapped_column(Date)
    window_end: Mapped[date | None] = mapped_column(Date)
    hedge: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")   # open | closed | expired | no_call
    outcome: Mapped[dict | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = _now()


class TransmissionCalibration(Base):
    __tablename__ = "transmission_calibration"
    __table_args__ = (UniqueConstraint("link_class", "window", name="uq_transmission_calibration"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    link_class: Mapped[str] = mapped_column(Text)
    window: Mapped[str] = mapped_column(Text)
    beta: Mapped[float] = mapped_column(Float)
    se: Mapped[float] = mapped_column(Float)
    n: Mapped[int] = mapped_column(Integer)
    oos_beta: Mapped[float | None] = mapped_column(Float)
    oos_se: Mapped[float | None] = mapped_column(Float)
    oos_n: Mapped[int | None] = mapped_column(Integer)
    resid_sd: Mapped[float | None] = mapped_column(Float)
    tradable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    fitted_at: Mapped[datetime] = _now()


class BookPosition(Base):
    """A position in the user's book (local only). weight: % of capital, positive number; side: long | short."""

    __tablename__ = "book_positions"
    __table_args__ = (UniqueConstraint("user_id", "book", "entity_id", name="uq_book_position"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    book: Mapped[str] = mapped_column(Text, default="main", server_default="main")
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    side: Mapped[str] = mapped_column(Text)
    weight: Mapped[float] = mapped_column(Float)
    entry_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, default="manual", server_default="manual")
    updated_at: Mapped[datetime] = _now()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str | None] = mapped_column(Text)
    firm: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="active", server_default="active")   # active | disabled
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _now()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccessRequest(Base):
    __tablename__ = "access_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    firm: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    aum: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")   # pending | approved | rejected
    ip: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginToken(Base):
    __tablename__ = "login_tokens"

    hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invite_id: Mapped[int | None] = mapped_column(Integer)   # set for invite links (they live 7 days, not 15 minutes)


class UserSession(Base):
    __tablename__ = "sessions"

    hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ua: Mapped[str | None] = mapped_column(Text)


# --------------------------------------------------------------------------- evidence harness (rejo/harness)
class Job(Base):
    """Persistent work queue. `key` makes enqueueing idempotent; `checkpoint` lets a crashed job resume."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, index=True)          # verify_claim | fetch_transcript | reassess
    key: Mapped[str] = mapped_column(Text, unique=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued", index=True)  # queued|running|done|dead
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    run_after: Mapped[datetime] = _now()
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkpoint: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Document(Base):
    """A fetched page or PDF, kept so evidence quotes can be re-checked and nothing is fetched twice.
    `access` records refusals (robots, bot walls, paywalls) instead of working around them."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True)
    final_url: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    mime: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    access: Mapped[str] = mapped_column(Text, default="ok")      # ok | blocked | robots | paywall | error
    publisher: Mapped[str | None] = mapped_column(Text)          # registrable domain
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin_key: Mapped[str | None] = mapped_column(Text, index=True)   # shared origin: syndicated copies share it
    retrieved_at: Mapped[datetime] = _now()


class Verification(Base):
    """One verification run of one claim. Never edited: a re-run writes a new row and links the old one to it."""

    __tablename__ = "verifications"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    verdict: Mapped[str] = mapped_column(Text, index=True)  # SUPPORTED|CONTRADICTED|MIXED|INSUFFICIENT|ATTRIBUTED_ONLY
    claim_type: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[dict] = mapped_column(JSONB, default=dict)      # entity_id, product, period, metric, unit, currency, consolidation
    scope_key: Mapped[str | None] = mapped_column(Text, index=True)   # normalised scope, for reuse lookups
    atoms: Mapped[list] = mapped_column(JSONB, default=list)      # atomic sub-claims and their own verdicts
    rationale: Mapped[str] = mapped_column(Text, default="")
    uncertainty: Mapped[str | None] = mapped_column(Text)
    open_question: Mapped[str | None] = mapped_column(Text)
    review_at: Mapped[date | None] = mapped_column(Date)
    resolves_at: Mapped[date | None] = mapped_column(Date)       # forecasts: when it can be checked against outcome
    arm: Mapped[str] = mapped_column(Text, default="C", server_default="C")
    model: Mapped[str | None] = mapped_column(Text)
    policy_version: Mapped[str] = mapped_column(Text)
    search_trace: Mapped[list] = mapped_column(JSONB, default=list)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    pages_read: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    usd: Mapped[float] = mapped_column(Float, default=0.0)
    reused_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), default=list, server_default="{}")
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("verifications.id"))
    created_at: Mapped[datetime] = _now()


class EvidenceLink(Base):
    """A passage behind a verdict: the exact quote, where it sits, and how it relates to the claim."""

    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    verification_id: Mapped[int] = mapped_column(ForeignKey("verifications.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    evidence_claim_id: Mapped[int | None] = mapped_column(BigInteger)   # when the passage is an existing corpus claim
    url: Mapped[str | None] = mapped_column(Text)
    relation: Mapped[str] = mapped_column(Text)              # supports | contradicts | context
    grade: Mapped[str | None] = mapped_column(Text)          # correct | ambiguous | incorrect (document fit)
    exact_quote: Mapped[str] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)
    locator: Mapped[dict] = mapped_column(JSONB, default=dict)   # {offset} | {page} | {start_s, end_s}
    origin_key: Mapped[str | None] = mapped_column(Text)
    source_kind: Mapped[str | None] = mapped_column(Text)    # primary | official | secondary | transcript | social
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class HarnessMemory(Base):
    """Lessons from failed runs (Reflexion-style): bad entity matches, dead queries, domains that refuse us."""

    __tablename__ = "harness_memory"
    __table_args__ = (UniqueConstraint("scope", "kind", "note", name="uq_harness_memory"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(Text, index=True)      # entity:<id> | domain:<host>
    kind: Mapped[str] = mapped_column(Text)                   # bad_match | dead_query | needs_date_filter | blocked_domain
    note: Mapped[str] = mapped_column(Text)
    hits: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = _now()


class Label(Base):
    """Hand label for the verification eval: the yardstick the harness arms are measured against."""

    __tablename__ = "labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), unique=True)
    target: Mapped[str] = mapped_column(Text, default="claim", server_default="claim")   # claim | link
    link_id: Mapped[int | None] = mapped_column(ForeignKey("supply_relations.id", ondelete="CASCADE"), unique=True)
    category: Mapped[str] = mapped_column(Text)               # financial | supply | identity_date | forecast | wrong_number | transcript
    verdict: Mapped[str | None] = mapped_column(Text)         # None until labelled
    passage_url: Mapped[str | None] = mapped_column(Text)
    passage: Mapped[str | None] = mapped_column(Text)
    scope_note: Mapped[str | None] = mapped_column(Text)
    labeled_by: Mapped[int | None] = mapped_column(Integer)
    labeled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


# --------------------------------------------------------------------------- analyst workflow
class ThesisReview(Base):
    """Every human decision on a thesis: approving a proposed version, accepting or dismissing a kill fact,
    disputing a belief update, a note. Who, when, why."""

    __tablename__ = "thesis_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, default=0)
    target: Mapped[str] = mapped_column(Text)        # version | event | belief_update | thesis
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(Text)        # approve | reject | accept | dismiss | dispute | note
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()


class InboxAction(Base):
    """What a user did with an inbox item. A dismissed or done item does not come back; a snoozed one returns."""

    __tablename__ = "inbox_actions"
    __table_args__ = (UniqueConstraint("user_id", "ref", name="uq_inbox_action"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(Text)
    ref: Mapped[str] = mapped_column(Text)           # e.g. belief:123, event:45, gap:678
    action: Mapped[str] = mapped_column(Text)        # done | dismiss | snooze | correct
    reason: Mapped[str | None] = mapped_column(Text)  # wrong_company | not_this_assumption | wrong_link | known | ...
    note: Mapped[str] = mapped_column(Text, default="")
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


# --------------------------------------------------------------------------- companies and shared documents
class Org(Base):
    """A company (tenant). Its members share theses and their documents; books and inboxes stay per person."""

    __tablename__ = "orgs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, default="active", server_default="active")   # active | disabled
    settings: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")      # four_eyes: bool
    created_at: Mapped[datetime] = _now()


class Membership(Base):
    """One company per login."""

    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    role: Mapped[str] = mapped_column(Text, default="editor", server_default="editor")   # admin | editor | viewer
    invited_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()


class Invite(Base):
    """An invitation into a company: pending until the link is used, then accepted (or revoked by an admin)."""

    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(Text, default="editor", server_default="editor")
    invited_by: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")   # pending | accepted | revoked
    sent_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class ThesisDoc(Base):
    """The living document of a thesis lineage, edited together in real time (Yjs state + its ProseMirror JSON).
    Publishing it creates a new (proposed) thesis version."""

    __tablename__ = "thesis_docs"

    lineage_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ydoc: Mapped[bytes | None] = mapped_column(LargeBinary)
    json: Mapped[dict | None] = mapped_column(JSONB)
    seeded_from: Mapped[int | None] = mapped_column(Integer)        # thesis version the document started from
    published_version: Mapped[int | None] = mapped_column(Integer)  # thesis id of the last publish
    updated_by: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = _now()


class DocComment(Base):
    """A comment in a thesis document. Anchored with Yjs relative positions, so it stays on its text while others
    edit, and a viewer can comment without changing the document. Replies share the thread_id."""

    __tablename__ = "doc_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(36), index=True)
    lineage_id: Mapped[int] = mapped_column(Integer, index=True)
    org_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    anchor: Mapped[dict | None] = mapped_column(JSONB)       # {"from": RelativePositionJSON, "to": ...}; first comment only
    quote: Mapped[str | None] = mapped_column(Text)
    mentions: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    created_at: Mapped[datetime] = _now()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[int | None] = mapped_column(Integer)


# --------------------------------------------------------------------------- sales outreach (rejo/outreach)
class Prospect(Base):
    """A firm on the reach list. `email` is only ever the firm's own published inbox (never guessed); `channel` follows
    the recipient country's consent rule: email where B2B email with an opt-out is allowed, otherwise linkedin."""

    __tablename__ = "prospects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    firm: Mapped[str] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(Text)
    contact_name: Mapped[str | None] = mapped_column(Text)
    contact_title: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text, default="en", server_default="en")
    hook: Mapped[str | None] = mapped_column(Text)
    hook_facts: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")   # [{text, url}]
    holdings: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")     # [{name, ticker, weight, source}]
    holdings_basis: Mapped[str | None] = mapped_column(Text)   # e.g. "13F as of 2026-06-30"
    salutation: Mapped[str | None] = mapped_column(Text)       # mr | ms, set by hand; never guessed from a first name
    channel: Mapped[str] = mapped_column(Text, default="linkedin", server_default="linkedin")   # email | linkedin
    rule: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="draft", server_default="draft")
    # draft | scheduled | sent | viewed | replied | opted_out | bounced | linkedin_sent
    page_token: Mapped[str] = mapped_column(Text, unique=True)
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class OutreachMessage(Base):
    __tablename__ = "outreach_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prospect_id: Mapped[int] = mapped_column(ForeignKey("prospects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text, default="first", server_default="first")   # first | follow_up
    subject: Mapped[str] = mapped_column(Text, default="", server_default="")
    body_md: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(Text, default="draft", server_default="draft")   # draft | scheduled | sent | failed
    resend_id: Mapped[str | None] = mapped_column(Text, index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class OutreachEvent(Base):
    __tablename__ = "outreach_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prospect_id: Mapped[int] = mapped_column(ForeignKey("prospects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    # sent | delivered | bounced | complained | page_view | play | progress_25|50|75|100 | cta_click | unsubscribed | ...
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    at: Mapped[datetime] = _now()


class Suppression(Base):
    """Addresses (or whole domains, prefixed with @) that must never be emailed again."""

    __tablename__ = "suppressions"

    value: Mapped[str] = mapped_column(Text, primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = _now()


# ------------------------------------------------------------------ company signals: insiders, stakes, executive changes
class Officer(Base):
    """A director, officer or 10% owner as named in SEC ownership filings. Keyed by the SEC's owner CIK, not by name.
    Professional data only: the addresses and ownership notes in those filings are never stored."""

    __tablename__ = "officers"
    __table_args__ = (UniqueConstraint("entity_id", "owner_cik", name="uq_officer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    owner_cik: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_officer: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_director: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    first_seen: Mapped[date] = mapped_column(Date)
    last_seen: Mapped[date] = mapped_column(Date)


class InsiderTrade(Base):
    """One non-derivative transaction line of a Form 4/5, or one planned sale (Form 144, code '144')."""

    __tablename__ = "insider_trades"
    __table_args__ = (UniqueConstraint("accession", "line", name="uq_insider_trade"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    accession: Mapped[str] = mapped_column(Text)
    line: Mapped[int] = mapped_column(Integer)
    form: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("officers.id", ondelete="SET NULL"), index=True)
    day: Mapped[date] = mapped_column(Date)                     # when it was traded
    filed: Mapped[date] = mapped_column(Date, index=True)       # when the market could know
    code: Mapped[str] = mapped_column(Text)                     # P buy, S sale, M exercise, A grant, F tax, G gift, 144 planned
    acquired: Mapped[bool] = mapped_column(Boolean)
    shares: Mapped[float] = mapped_column(Float)
    price: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    held_after: Mapped[float | None] = mapped_column(Float)     # the owner's total after the whole filing
    plan_10b5_1: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    superseded: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")   # replaced by an amendment
    url: Mapped[str] = mapped_column(Text)


class SignalFiling(Base):
    """Filings already processed for a company, so a rerun does nothing and a failed download is retried."""

    __tablename__ = "signal_filings"

    accession: Mapped[str] = mapped_column(Text, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True)
    form: Mapped[str] = mapped_column(Text)
    filed: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text)                   # ok | error | backfill
    created_at: Mapped[datetime] = _now()


class CompanySignal(Base):
    """A dated company event worth a look. `day` is when it became public, never when it happened."""

    __tablename__ = "company_signals"
    __table_args__ = (Index("ix_company_signals_entity_day", "entity_id", "day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("officers.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(Text, index=True)         # rejo/signals/__init__.py KINDS
    day: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, default="", server_default="")
    value: Mapped[float | None] = mapped_column(Float)
    severity: Mapped[int] = mapped_column(Integer, default=1, server_default="1")   # 1 context, 2 notable, 3 strong
    url: Mapped[str] = mapped_column(Text)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = _now()


# ------------------------------------------------------------------ chain: Solana assets, sourced dependencies, intents
class ChainNode(Base):
    """A Solana asset or protocol (a token, an LST, a stablecoin, an oracle, a bridge, a venue)."""

    __tablename__ = "chain_nodes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)            # e.g. "jto", "pyth"
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)        # chain | stablecoin | lst | oracle | bridge | dex | lending | perps | staking | depin | meme
    symbol: Mapped[str | None] = mapped_column(Text)
    mint: Mapped[str | None] = mapped_column(Text)                             # SPL mint (prices, transfers)
    aurora_asset: Mapped[str | None] = mapped_column(Text)                     # Aurora Intents assetId when tradable
    decimals: Mapped[int | None] = mapped_column(Integer)
    llama_slug: Mapped[str | None] = mapped_column(Text)                       # DefiLlama protocol (TVL, fees)
    docs: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    blurb: Mapped[str] = mapped_column(Text, default="", server_default="")
    chain: Mapped[str | None] = mapped_column(Text, index=True)                # home chain: solana, ethereum, bitcoin, multi
    coin_id: Mapped[str | None] = mapped_column(Text)                          # DefiLlama coins key: coingecko:<id> | <chain>:<address>
    category: Mapped[str | None] = mapped_column(Text)                         # DefiLlama category (Lending, Dexs, Liquid Staking...)
    tvl: Mapped[float | None] = mapped_column(Float)                           # last seen TVL / supply, for ranking
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"), index=True)
    updated_at: Mapped[datetime] = _now()


class ChainEdge(Base):
    """src depends on dst, with the verbatim sentence from the source page that says so."""

    __tablename__ = "chain_edges"
    __table_args__ = (UniqueConstraint("src", "dst", "kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    src: Mapped[str] = mapped_column(ForeignKey("chain_nodes.id", ondelete="CASCADE"), index=True)
    dst: Mapped[str] = mapped_column(ForeignKey("chain_nodes.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(Text)        # oracle | bridge | collateral | stake | venue | issuer | built_on | integrates
    quote: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")   # quote found verbatim on the page
    exposure_usd: Mapped[float | None] = mapped_column(Float)                 # how much of dst sits in src (e.g. collateral)
    created_at: Mapped[datetime] = _now()


class ChainStrategy(Base):
    """A user's rule on one asset: it proposes intents; the user approves and signs every one."""

    __tablename__ = "chain_strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(Text)
    node_id: Mapped[str] = mapped_column(ForeignKey("chain_nodes.id"))
    rule: Mapped[str] = mapped_column(Text)        # dca | dip_buy | thesis_guard
    params: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    kill_facts: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    thesis: Mapped[str] = mapped_column(Text, default="", server_default="")
    thesis_id: Mapped[int | None] = mapped_column(ForeignKey("theses.id", ondelete="SET NULL"))   # its kill facts guard the strategy
    wallet: Mapped[str | None] = mapped_column(Text)                           # the user's Solana address
    confidential: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_eval_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = _now()


class ChainIntent(Base):
    """One swap through Aurora Intents: proposed -> quoted (deposit address) -> deposited -> SUCCESS / REFUNDED / FAILED."""

    __tablename__ = "chain_intents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    strategy_id: Mapped[int | None] = mapped_column(ForeignKey("chain_strategies.id", ondelete="SET NULL"), index=True)
    side: Mapped[str] = mapped_column(Text)        # buy | sell
    origin_asset: Mapped[str] = mapped_column(Text)
    destination_asset: Mapped[str] = mapped_column(Text)
    amount: Mapped[str] = mapped_column(Text)      # origin amount, smallest units (EXACT_INPUT)
    amount_usd: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    wallet: Mapped[str | None] = mapped_column(Text)
    confidential: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    status: Mapped[str] = mapped_column(Text, default="proposed", server_default="proposed", index=True)
    preview: Mapped[dict | None] = mapped_column(JSONB)                        # dry quote
    quote: Mapped[dict | None] = mapped_column(JSONB)                          # live quote (has the deposit address)
    deposit_address: Mapped[str | None] = mapped_column(Text, index=True)
    deposit_tx: Mapped[str | None] = mapped_column(Text)
    swap: Mapped[dict | None] = mapped_column(JSONB)                           # last status payload
    origin_chain: Mapped[str] = mapped_column(Text, default="sol", server_default="sol")   # Aurora chain slug the user pays on
    origin_symbol: Mapped[str | None] = mapped_column(Text)
    origin_contract: Mapped[str | None] = mapped_column(Text)                  # token contract / mint (None = native coin)
    origin_decimals: Mapped[int | None] = mapped_column(Integer)
    refund_to: Mapped[str | None] = mapped_column(Text)                        # the user's address on the origin chain
    slippage_bps: Mapped[int | None] = mapped_column(Integer)                  # None = the configured default
    timeline: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")   # [{at, step, note, ...}]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

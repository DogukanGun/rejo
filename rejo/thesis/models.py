"""Structured shapes the models must return. Adapted from dragonfly's
mechanism/thesis_kg Thesis (claim, reasoning, supporting facts, risks,
disconfirming signals, gaps), with falsifiers made machine-checkable."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class QueryPlan(BaseModel):
    entities: list[str] = Field(description="Companies, technologies, markets the question turns on (canonical names, tickers where public)")
    metrics: list[str] = Field(description="snake_case quantities that would decide it, e.g. hbm_contract_price_qoq")
    support_queries: list[str] = Field(description="4-8 short keyword searches for evidence FOR plausible answers")
    counter_queries: list[str] = Field(description="3-6 short keyword searches for evidence AGAINST / alternative explanations")


class Cited(BaseModel):
    text: str
    claim_ids: list[int] = Field(description="ids of retrieved claims that support this statement; at least one")


class Support(BaseModel):
    claim_id: int
    role: str = Field(description="what this claim contributes to the argument")


class Counter(BaseModel):
    claim_id: int
    why: str = Field(description="how it cuts against the thesis")


class FalsifierSpec(BaseModel):
    description: str = Field(description="an observable development that would show the thesis is wrong (or must be revised)")
    entities: list[str]
    metric: str | None = Field(None, description="snake_case metric if quantitative")
    comparator: Literal["<", "<=", ">", ">=", "=="] | None = None
    threshold: float | None = None
    effect: Literal["kill_risk", "revise", "strengthen"] = "kill_risk"


class PillarSpec(BaseModel):
    text: str = Field(description="one sub-belief the thesis depends on, stated so evidence can confirm or refute it")
    p: float = Field(description="your probability this pillar holds, as a decimal between 0 and 1 (e.g. 0.65)")
    entities: list[str] = Field(default_factory=list)
    metric: str | None = Field(None, description="snake_case metric that would measure it, if any")


class ThesisDraft(BaseModel):
    title: str
    claim: str = Field(description="the thesis in one or two sentences")
    stance: Literal["long", "short", "neutral"]
    mechanism: list[Cited] = Field(description="the causal chain, step by step, each step cited")
    supporting: list[Support]
    counter: list[Counter]
    risks: list[Cited]
    falsifiers: list[FalsifierSpec] = Field(description="3-6 concrete, monitorable falsifiers")
    priced_in_view: str = Field(description="what the evidence says about whether the market already reflects this")
    confidence: float = Field(ge=0, le=1)
    gaps: list[str] = Field(description="evidence the thesis needs that the retrieved claims do not contain")
    pillars: list[PillarSpec] = Field(default_factory=list,
                                      description="2-5 sub-beliefs that must ALL hold for the thesis to be right")
    probability: float | None = Field(None, description="probability the thesis is right by the horizon, a decimal between 0 and 1 (e.g. 0.55)")
    horizon_months: int = Field(12, ge=1, le=60)
    outcome: str | None = Field(None, description="what must be observably true by the horizon for the thesis to resolve "
                                "YES, stated so a third party could check it: the metric or event, the threshold, the date")
    resolution_metric: str | None = Field(None, description="snake_case metric that decides the outcome, if one does")


class PillarCheck(BaseModel):
    bears_on_it: bool = Field(description="does the evidence genuinely bear on this pillar (not just the same topic)?")
    direction: str = Field(description="supports | contradicts | neutral")
    strength: str = Field(description="weak | moderate | strong")
    explanation: str


class Audit(BaseModel):
    verdict: Literal["sound", "needs_revision", "unsupported"]
    unsupported_statements: list[str] = Field(description="statements in the draft not backed by their cited claims")
    contradicted_by: list[int] = Field(description="claim ids in the evidence that contradict the thesis but were not addressed")
    overconfidence: bool
    adjusted_confidence: float = Field(ge=0, le=1)
    notes: str
    inconsistent_with_notes: list[str] = Field(default_factory=list,
                                               description="draft statements that contradict the living notes without justification")


class FalsifierCheck(BaseModel):
    bears_on_it: bool = Field(description="does the new claim actually bear on this falsifier?")
    effect: Literal["kill_risk", "revise", "strengthen", "none"]
    explanation: str

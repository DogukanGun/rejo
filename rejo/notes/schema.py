"""What the note writer returns. Every factual sentence carries claim ids; numbers carry exactly one receipt."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Line(BaseModel):
    text: str = Field(description="one sentence")
    claim_ids: list[int] = Field(default_factory=list, description="ids of the evidence claims that back it")


class Number(BaseModel):
    label: str = Field(description="what the number is, e.g. 'Revenue, quarter ended 2026-07-26'")
    value: str = Field(description="the number as written, with unit, e.g. '$96.2B', '+56% YoY', '75.0%'")
    claim_id: int = Field(description="the one evidence claim this number comes from")


class CompanyNoteOut(BaseModel):
    headline: str = Field(description="one line: what matters about this company right now")
    what_it_is: str = Field(description="1-2 sentences: business, position in its industry")
    current_story: list[Line] = Field(description="3-6 sentences: what is happening now, each cited")
    key_numbers: list[Number] = Field(default_factory=list, description="up to 8, each from one claim")
    what_changed: list[Line] = Field(default_factory=list, description="what is new versus the previous note (empty on the first note)")
    open_questions: list[str] = Field(default_factory=list, description="2-4 questions an analyst should answer next")


class EdgeNoteOut(BaseModel):
    headline: str = Field(description="one line: why this connection matters right now")
    current_state: list[Line] = Field(description="2-5 sentences on the relationship as the evidence shows it, each cited")
    dependency: str = Field(description="who depends on whom and how much (share of revenue/supply if stated); say 'unknown' if not")
    who_depends: Literal["A_on_B", "B_on_A", "mutual", "rivals", "unknown"] = Field(
        description="A_on_B = company A depends on company B; B_on_A = B depends on A")
    what_changed: list[Line] = Field(default_factory=list, description="what is new versus the previous note")
    key_numbers: list[Number] = Field(default_factory=list, description="up to 6, each from one claim")
    break_or_strengthen: list[str] = Field(default_factory=list, description="2-4 observable developments that would weaken or strengthen the link")

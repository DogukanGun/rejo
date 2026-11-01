"""Stopping rules. A job stops when the evidence is enough, or when queries, pages, seconds or dollars run out; the
daily cap stops the whole worker. Hitting a limit returns the unresolved question, never a manufactured answer."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from rejo import llm
from rejo.config import settings

LEDGER = "verify"


class OutOfBudget(Exception):
    def __init__(self, what: str):
        super().__init__(what)
        self.what = what


@dataclass
class Budget:
    queries: int = 5
    pages: int = 8
    usd: float = 0.30
    seconds: float = 240
    used_queries: int = 0
    used_pages: int = 0
    used_usd: float = 0.0
    tool_calls: int = 0
    started: float = field(default_factory=time.monotonic)

    @classmethod
    def default(cls) -> "Budget":
        s = settings()
        return cls(queries=s.verify_max_queries, pages=s.verify_max_pages, usd=s.verify_job_usd,
                   seconds=s.verify_job_seconds)

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def check(self) -> None:
        if self.used_usd >= self.usd:
            raise OutOfBudget(f"job cost cap ${self.usd:.2f}")
        if self.elapsed() >= self.seconds:
            raise OutOfBudget(f"time limit {self.seconds:.0f}s")

    def take_query(self) -> None:
        self.check()
        if self.used_queries >= self.queries:
            raise OutOfBudget(f"query limit {self.queries}")
        self.used_queries += 1
        self.tool_calls += 1

    def take_page(self) -> None:
        self.check()
        if self.used_pages >= self.pages:
            raise OutOfBudget(f"page limit {self.pages}")
        self.used_pages += 1
        self.tool_calls += 1

    def charge(self, usd: float) -> None:
        self.used_usd += usd or 0.0

    def left(self) -> str:
        return (f"{self.queries - self.used_queries} searches, {self.pages - self.used_pages} page opens, "
                f"${max(0.0, self.usd - self.used_usd):.3f} left")


async def daily_left() -> float:
    return settings().verify_daily_budget_usd - await llm.spent_today(LEDGER)

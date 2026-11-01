"""The lens: which industries the workspace is scoped to. One resolver shared by every endpoint.

A lens is a comma list of terms: `ind:<industry slug>`, `sec:<GICS sector>`, `sub:<GICS sub-industry>`; empty or `all`
means everything. The web app sends it on every request (`?lens=`, from its cookie); without one, the stored
preference (user_prefs 'lens') applies, so background jobs (brief, idea engine) see the same scope."""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import UserPref, get_session
from rejo.industry.chains import BY_SLUG


@dataclass
class Lens:
    industries: list[str] = field(default_factory=list)
    sectors: list[str] = field(default_factory=list)
    subs: list[str] = field(default_factory=list)
    ids: list[int] | None = None          # entity ids in scope; None = everything
    sector_set: list[str] = field(default_factory=list)   # GICS sectors its companies belong to

    @property
    def all(self) -> bool:
        return self.ids is None

    def has(self, eid: int | None) -> bool:
        return self.ids is None or (eid is not None and eid in self._set)

    def any(self, eids) -> bool:
        return self.ids is None or bool(self._set.intersection(eids or ()))

    @property
    def _set(self) -> set[int]:
        if not hasattr(self, "_s"):
            self._s = set(self.ids or ())
        return self._s

    @property
    def label(self) -> str:
        parts = [BY_SLUG[i].name for i in self.industries if i in BY_SLUG] + self.sectors + self.subs
        return ", ".join(parts) if parts else "All industries"

    def as_dict(self) -> dict:
        return {"industries": self.industries, "sectors": self.sectors, "subs": self.subs, "label": self.label,
                "n_companies": None if self.ids is None else len(self.ids)}


def parse(raw: str | None) -> tuple[list[str], list[str], list[str]] | None:
    """None = not given; ([], [], []) = explicitly everything."""
    if raw is None:
        return None
    inds, secs, subs = [], [], []
    for term in (t.strip() for t in raw.split(",")):
        if not term or term == "all":
            continue
        kind, _, val = term.partition(":")
        {"ind": inds, "sec": secs, "sub": subs}.get(kind, inds).append(val or kind)
    return inds, secs, subs


def to_param(inds: list[str], secs: list[str], subs: list[str]) -> str:
    return ",".join([f"ind:{x}" for x in inds] + [f"sec:{x}" for x in secs] + [f"sub:{x}" for x in subs]) or "all"


async def stored(s: AsyncSession) -> str | None:
    from rejo.auth import uid

    p = await s.get(UserPref, (uid(), "lens"))
    return (p.value or {}).get("param") if p else None


async def resolve(s: AsyncSession, raw: str | None) -> Lens:
    got = parse(raw if raw is not None else await stored(s))
    if not got or not any(got):
        return Lens()
    inds, secs, subs = got
    rows = (await s.execute(text("""
        SELECT id, sector FROM entities WHERE industry = ANY(:i) OR sector = ANY(:s) OR sub_industry = ANY(:u)"""),
        {"i": inds, "s": secs, "u": subs})).all()
    return Lens(inds, secs, subs, [r[0] for r in rows], sorted({r[1] for r in rows if r[1]}))


async def lens_dep(lens: str | None = Query(None, description="ind:<slug>,sec:<sector>,sub:<sub-industry>; 'all' for everything"),
                   s: AsyncSession = Depends(get_session)) -> Lens:
    return await resolve(s, lens)


async def current(s: AsyncSession) -> Lens:
    """The stored lens (for background jobs)."""
    return await resolve(s, None)


async def thesis_ids(s: AsyncSession, lens: Lens) -> set[int] | None:
    """Theses touching the lens: through their cited claims, pillars or kill facts. None = no restriction."""
    if lens.all:
        return None
    rows = (await s.execute(text("""
        SELECT DISTINCT tc.thesis_id FROM thesis_claims tc JOIN claims c ON c.id = tc.claim_id WHERE c.entity_ids && CAST(:e AS int[])
        UNION SELECT DISTINCT thesis_id FROM pillars WHERE entity_ids && CAST(:e AS int[])
        UNION SELECT DISTINCT thesis_id FROM falsifiers WHERE entity_ids && CAST(:e AS int[])"""), {"e": lens.ids})).all()
    return {r[0] for r in rows}

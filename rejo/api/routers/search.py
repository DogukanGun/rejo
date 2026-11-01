"""⌘K: one query, grouped results across entities, claims, sources, theses."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import visible
from rejo.db import Claim, Source, Thesis, get_session

router = APIRouter()


@router.get("/search")
async def search(q: str, s: AsyncSession = Depends(get_session)):
    q = q.strip()
    if len(q) < 2:
        return {"entities": [], "claims": [], "sources": [], "theses": []}
    ents = (await s.execute(text("""
        SELECT en.id, en.name, en.kind, en.ticker,
               (SELECT count(*) FROM claims c WHERE en.id = ANY(c.entity_ids)) n
        FROM entities en WHERE en.id IN (SELECT entity_id FROM entity_aliases WHERE alias LIKE :p)
           OR en.name ILIKE :i OR en.ticker = upper(:q)
        ORDER BY n DESC LIMIT 6"""), {"p": f"{q.lower()}%", "i": f"%{q}%", "q": q})).mappings().all()
    tsq = func.websearch_to_tsquery("english", q)
    claims = (await s.execute(select(Claim.id, Claim.text, Claim.decision, Claim.as_of, Source.name)
                              .join(Source, Source.id == Claim.source_id).where(Claim.tsv.op("@@")(tsq))
                              .order_by((func.ts_rank_cd(Claim.tsv, tsq) * func.coalesce(Claim.score, 50)).desc())
                              .limit(6))).mappings().all()
    sources = (await s.execute(select(Source.id, Source.name, Source.channel, Source.resolve_status)
                               .where(Source.name.ilike(f"%{q}%")).limit(5))).mappings().all()
    theses = (await s.execute(select(Thesis.id, Thesis.title, Thesis.status).where(
        Thesis.superseded_by.is_(None), visible(), (Thesis.title.ilike(f"%{q}%")) | (Thesis.question.ilike(f"%{q}%"))).limit(5))).mappings().all()
    return {"entities": [dict(r) for r in ents], "claims": [dict(r) for r in claims],
            "sources": [dict(r) for r in sources], "theses": [dict(r) for r in theses]}

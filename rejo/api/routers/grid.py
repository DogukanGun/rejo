"""Entity x question grid (Hebbia-style). Every cell is grounded in cited claims.

Fill = deterministic retrieval first: claims about the row entity, matched on the column's metric key
or (any-term) full-text on the question, best score/most recent first. Optionally one cheap Grok call per
cell writes a <=25-word answer *only* from those claims and must cite them; citations outside the retrieved
set are dropped. LLM cells respect the daily budget and are skipped (not failed) when it is spent.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from rejo import llm
from rejo.api.routers.common import claim_row
from rejo.db import Claim, Entity, Grid, GridCell, Item, Source, WatchlistEntity, get_session
from rejo.evidence.metrics import canonical

router = APIRouter()


class GridIn(BaseModel):
    name: str
    watchlist_id: int | None = None
    entity_ids: list[int] = []
    questions: list[dict] = Field(default_factory=list)  # [{"q": "HBM exposure", "metric": "hbm_contract_price"}]


class CellAnswer(BaseModel):
    answer: str = Field(description="At most 25 words, answering the question for this entity from the claims only")
    claim_ids: list[int] = Field(description="ids of the claims that support the answer")
    confirmed: bool = Field(description="true only if two or more independent sources agree")


CELL_SYSTEM = """You fill one cell of a research grid: answer the column question for the row entity using ONLY the \
numbered claims given. Be concrete (numbers, dates). If the claims do not answer the question, answer \
"No evidence yet" and cite nothing."""


async def _rows(s: AsyncSession, g: Grid) -> list[Entity]:
    ids = g.entity_ids or []
    if g.watchlist_id:
        ids = (await s.scalars(select(WatchlistEntity.entity_id).where(WatchlistEntity.watchlist_id == g.watchlist_id))).all()
    return list((await s.scalars(select(Entity).where(Entity.id.in_(ids)).order_by(Entity.name))).all()) if ids else []


async def _retrieve(s: AsyncSession, eid: int, q: dict, k: int = 4) -> list[tuple[Claim, Source, Item]]:
    base = (select(Claim, Source, Item).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
            .where(Claim.entity_ids.overlap([eid]), Claim.superseded_by.is_(None), func.coalesce(Claim.decision, "") != "discard"))
    conds = []
    if q.get("metric"):
        conds.append(Claim.metric_key == canonical(q["metric"])[0])
    words = [w for w in re.findall(r"[A-Za-z0-9$.-]{3,}", q.get("q", "")) if w.lower() not in ("the", "and", "for", "with", "what")]
    if words:
        conds.append(Claim.tsv.op("@@")(func.websearch_to_tsquery("english", " or ".join(words))))
    if conds:
        base = base.where(or_(*conds))
    return list((await s.execute(base.order_by(func.coalesce(Claim.score, 0).desc(), Claim.as_of.desc()).limit(k))).all())


@router.get("/grids")
async def grids(s: AsyncSession = Depends(get_session)):
    return [{"id": g.id, "name": g.name, "watchlist_id": g.watchlist_id, "questions": g.questions, "created_at": g.created_at}
            for g in (await s.scalars(select(Grid).order_by(Grid.created_at.desc()))).all()]


@router.post("/grids")
async def create_grid(body: GridIn, s: AsyncSession = Depends(get_session)):
    g = Grid(name=body.name.strip()[:120], watchlist_id=body.watchlist_id, entity_ids=body.entity_ids,
             questions=[{"q": q.get("q", "").strip()[:120], "metric": (q.get("metric") or None)} for q in body.questions if q.get("q")])
    s.add(g)
    await s.commit()
    return {"id": g.id}


@router.patch("/grids/{gid}")
async def update_grid(gid: int, body: GridIn, s: AsyncSession = Depends(get_session)):
    g = await s.get(Grid, gid)
    if not g:
        raise HTTPException(404)
    g.name, g.watchlist_id, g.entity_ids = body.name.strip()[:120], body.watchlist_id, body.entity_ids
    g.questions = [{"q": q.get("q", "").strip()[:120], "metric": (q.get("metric") or None)} for q in body.questions if q.get("q")]
    await s.execute(delete(GridCell).where(GridCell.grid_id == gid))  # columns changed: cells are stale
    await s.commit()
    return {"ok": True}


@router.delete("/grids/{gid}")
async def delete_grid(gid: int, s: AsyncSession = Depends(get_session)):
    await s.execute(delete(Grid).where(Grid.id == gid))
    await s.commit()
    return {"ok": True}


@router.get("/grids/{gid}")
async def grid(gid: int, s: AsyncSession = Depends(get_session)):
    g = await s.get(Grid, gid)
    if not g:
        raise HTTPException(404)
    rows = await _rows(s, g)
    cells = (await s.scalars(select(GridCell).where(GridCell.grid_id == gid))).all()
    cids = sorted({c for cell in cells for c in cell.claim_ids})
    claims = {}
    if cids:
        for c, src, it in (await s.execute(select(Claim, Source, Item).join(Source, Source.id == Claim.source_id)
                                           .join(Item, Item.id == Claim.item_id).where(Claim.id.in_(cids)))).all():
            claims[c.id] = claim_row(c, src, it)
    out = {}
    for cell in cells:
        cs = [claims[i] for i in cell.claim_ids if i in claims]
        out[f"{cell.entity_id}:{cell.question_idx}"] = {
            "answer": cell.answer, "answered_by": cell.answered_by, "claims": cs, "updated_at": cell.updated_at,
            "sources": len({c["source"]["id"] for c in cs}),
            "best_tier": min((c["source"]["tier"] or "U" for c in cs), default=None, key=lambda t: "ABCUX".find(t) if t in "ABCUX" else 9),
            "latest": max((str(c["as_of"]) for c in cs), default=None),
            "score": max((c["score"] or 0 for c in cs), default=None)}
    return {"id": g.id, "name": g.name, "watchlist_id": g.watchlist_id, "questions": g.questions,
            "rows": [{"id": e.id, "name": e.name, "ticker": e.ticker, "kind": e.kind} for e in rows], "cells": out}


@router.post("/grids/{gid}/fill")
async def fill(gid: int, use_llm: bool = Query(False), s: AsyncSession = Depends(get_session)):
    g = await s.get(Grid, gid)
    if not g:
        raise HTTPException(404)
    stats = {"cells": 0, "with_evidence": 0, "llm": 0, "usd": 0.0, "budget_stop": False}
    for e in await _rows(s, g):
        for qi, q in enumerate(g.questions):
            found = await _retrieve(s, e.id, q)
            ids = [c.id for c, _, _ in found]
            answer, by, usd = (found[0][0].text if found else None), "retrieval", 0.0
            if found and use_llm and llm.available() and not stats["budget_stop"]:
                block = "\n".join(f"#{c.id} | {c.as_of} | {src.name} (tier {src.tier or 'U'}) | {c.text}" for c, src, _ in found)
                try:
                    before = await llm.spent_today("llm")
                    a = await llm.structured(CellAnswer, system=CELL_SYSTEM, tier="bulk", effort="low", max_tokens=600,
                                             user=f"Entity: {e.name}\nQuestion: {q['q']}\n\n" + llm.source_block(block, kind="claims"))
                    usd = round(await llm.spent_today("llm") - before, 6)
                    cited = [i for i in a.claim_ids if i in ids]
                    if cited or a.answer.lower().startswith("no evidence"):
                        answer, by, ids = a.answer, "llm", cited or ids
                        stats["llm"] += 1
                except llm.BudgetExceeded:
                    stats["budget_stop"] = True
                except llm.LLMError:
                    pass
            await s.execute(insert(GridCell).values(grid_id=gid, entity_id=e.id, question_idx=qi, claim_ids=ids, answer=answer,
                                                    answered_by=by, usd=usd, updated_at=datetime.now(timezone.utc))
                            .on_conflict_do_update(index_elements=[GridCell.grid_id, GridCell.entity_id, GridCell.question_idx],
                                                   set_={"claim_ids": ids, "answer": answer, "answered_by": by, "usd": usd,
                                                         "updated_at": datetime.now(timezone.utc)}))
            stats["cells"] += 1
            stats["with_evidence"] += 1 if found else 0
            stats["usd"] = round(stats["usd"] + usd, 6)
    await s.commit()
    return stats

"""Evidence explorer: faceted, keyset-paginated claims, and one claim in full context."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, any_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import visible
from rejo.api.lens import Lens, lens_dep
from rejo.api.routers.common import claim_row
from rejo.db import Claim, Entity, Item, Source, Thesis, ThesisClaim, get_session

router = APIRouter()

FACETS = {
    "decision": Claim.decision, "status": Claim.status, "evidence_class": Claim.evidence_class, "channel": Source.channel,
    "tier": func.coalesce(Source.tier, "U"), "metric_key": Claim.metric_key,
}


def lens_cond(lens: Lens | None):
    """In the lens: tagged with one of its industries, or about one of its companies."""
    if lens is None or lens.all:
        return None
    return or_(Claim.industries.overlap(lens.industries or ["-"]), Claim.entity_ids.overlap(lens.ids or [-1]))


def _filters(decision, layer, tier, channel, evidence_class, entity, metric_key, q, date_from, date_to, status="",
             sector="", theme="", stage="", industry="", lens: Lens | None = None):
    conds = [Claim.superseded_by.is_(None)]
    if (lc := lens_cond(lens)) is not None:
        conds.append(lc)
    if stage:
        conds.append(Claim.stage.in_(stage.split(",")))
    if industry:
        conds.append(Claim.industries.overlap(industry.split(",")))
    if sector:  # tagged with the sector, or about one of its companies
        from rejo.db import Entity

        ids = select(func.array_agg(Entity.id)).where(Entity.sector == sector).scalar_subquery()
        conds.append(or_(Claim.sectors.any(sector), Claim.entity_ids.op("&&")(ids)))
    if theme:
        conds.append(Claim.themes.any(theme))
    if status:
        conds.append(Claim.status.in_(status.split(",")))
    if decision:
        conds.append(Claim.decision.in_(decision.split(",")))
    if layer:
        conds.append(Claim.layers.overlap(layer.split(",")))
    if tier:
        conds.append(func.coalesce(Source.tier, "U").in_(tier.split(",")))
    if channel:
        conds.append(Source.channel.in_(channel.split(",")))
    if evidence_class:
        conds.append(Claim.evidence_class.in_(evidence_class.split(",")))
    if entity:
        conds.append(Claim.entity_ids.overlap([int(x) for x in entity.split(",")]))
    if metric_key:
        conds.append(Claim.metric_key == metric_key)
    if q:
        conds.append(Claim.tsv.op("@@")(func.websearch_to_tsquery("english", q)))
    if date_from:
        conds.append(Claim.as_of >= date_from)
    if date_to:
        conds.append(Claim.as_of <= date_to)
    return conds


@router.get("/claims")
async def claims(decision: str = "", status: str = "", layer: str = "", tier: str = "", channel: str = "", evidence_class: str = "",
                 entity: str = "", metric_key: str = "", q: str = "", date_from: date | None = None,
                 date_to: date | None = None, sort: str = Query("date", pattern="^(date|score)$"),
                 cursor: str = "", limit: int = Query(100, le=500), facets: bool = True, sector: str = "", theme: str = "",
                 stage: str = "", industry: str = "", lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    conds = _filters(decision, layer, tier, channel, evidence_class, entity, metric_key, q, date_from, date_to, status, sector, theme,
                     stage, industry, lens)
    base = select(Claim, Source, Item).join(Source, Source.id == Claim.source_id).join(Item, Item.id == Claim.item_id)
    stmt = base.where(*conds)
    # Keyset pagination: (as_of, id) or (score, id), both descending.
    if cursor:
        k, cid = cursor.rsplit("|", 1)
        if sort == "date":
            stmt = stmt.where(or_(Claim.as_of < date.fromisoformat(k), and_(Claim.as_of == date.fromisoformat(k), Claim.id < int(cid))))
        else:
            stmt = stmt.where(or_(func.coalesce(Claim.score, -1) < float(k),
                                  and_(func.coalesce(Claim.score, -1) == float(k), Claim.id < int(cid))))
    order = (Claim.as_of.desc(), Claim.id.desc()) if sort == "date" else (func.coalesce(Claim.score, -1).desc(), Claim.id.desc())
    rows = (await s.execute(stmt.order_by(*order).limit(limit))).all()
    items = [claim_row(c, src, it) for c, src, it in rows]
    nxt = None
    if len(rows) == limit:
        last = rows[-1][0]
        nxt = f"{last.as_of.isoformat() if sort == 'date' else (last.score if last.score is not None else -1)}|{last.id}"
    out = {"items": items, "next_cursor": nxt}
    if facets and not cursor:
        fbase = select(Claim.id).join(Source, Source.id == Claim.source_id).where(*conds).subquery()
        out["total"] = await s.scalar(select(func.count()).select_from(fbase))
        out["facets"] = {}
        for name, col in FACETS.items():
            q_ = (select(col, func.count()).select_from(Claim).join(Source, Source.id == Claim.source_id)
                  .where(*conds).group_by(col).order_by(func.count().desc()).limit(25))
            out["facets"][name] = [{"value": v, "n": n} for v, n in (await s.execute(q_)).all() if v is not None]
        sq = (select(Claim.stage, func.count()).select_from(Claim).join(Source, Source.id == Claim.source_id)
              .where(*conds, Claim.stage.is_not(None)).group_by(Claim.stage).order_by(func.count().desc()).limit(20))
        out["facets"]["stage"] = [{"value": v, "n": n} for v, n in (await s.execute(sq)).all()]
        iq = (select(func.unnest(Claim.industries).label("i"), func.count()).select_from(Claim)
              .join(Source, Source.id == Claim.source_id).where(*conds).group_by(text("i")).order_by(func.count().desc()))
        from rejo.industry.chains import BY_SLUG

        out["facets"]["industry"] = [{"value": v, "label": BY_SLUG[v].name if v in BY_SLUG else v, "n": n} for v, n in (await s.execute(iq)).all()]
        eq = (select(Entity.id, Entity.name, func.count()).select_from(Claim)
              .join(Source, Source.id == Claim.source_id).join(Entity, Entity.id == any_(Claim.entity_ids))
              .where(*conds).group_by(Entity.id).order_by(func.count().desc()).limit(25))
        out["facets"]["entity"] = [{"value": i, "label": n_, "n": n} for i, n_, n in (await s.execute(eq)).all()]
    return out


@router.get("/claims/{cid}")
async def claim(cid: int, s: AsyncSession = Depends(get_session)):
    row = (await s.execute(select(Claim, Source, Item).join(Source, Source.id == Claim.source_id)
                           .join(Item, Item.id == Claim.item_id).where(Claim.id == cid))).first()
    if not row:
        raise HTTPException(404)
    c, src, it = row
    text_ = f"{it.title}\n\n{it.body}"
    a = max(0, c.quote_start - 600)
    excerpt = {"before": text_[a : c.quote_start], "quote": text_[c.quote_start : c.quote_start + len(c.quote) + 40],
               "after": text_[c.quote_start + len(c.quote) + 40 : c.quote_start + len(c.quote) + 640], "truncated_start": a > 0}
    corro_ids = (c.score_parts or {}).get("corroborating_sources") or []
    corro = []
    if c.entity_ids:
        rows = (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id)
                                .where(Claim.id != c.id, Claim.entity_ids.overlap(c.entity_ids),
                                       Claim.source_id.in_(corro_ids) if corro_ids else Claim.metric_key == c.metric_key,
                                       Claim.as_of.between(c.as_of.fromordinal(c.as_of.toordinal() - 30), c.as_of))
                                .order_by(Claim.as_of.desc()).limit(8))).all()
        corro = [claim_row(x, xs) for x, xs in rows]
    theses = (await s.execute(select(Thesis.id, Thesis.title, Thesis.status, ThesisClaim.role)
                              .join(ThesisClaim, ThesisClaim.thesis_id == Thesis.id).where(ThesisClaim.claim_id == cid, visible()))).all()
    from rejo.db import Contradiction
    from rejo.evidence.score import W

    pairs = (await s.execute(select(Contradiction).where((Contradiction.claim_a == cid) | (Contradiction.claim_b == cid)))).scalars().all()
    other_ids = [p.claim_b if p.claim_a == cid else p.claim_a for p in pairs]
    disagree = []
    if other_ids:
        disagree = [{**claim_row(x, xs), "detail": next(p.detail for p in pairs if x.id in (p.claim_a, p.claim_b))}
                    for x, xs in (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id)
                                                   .where(Claim.id.in_(other_ids)))).all()]
    return {**claim_row(c, src, it), "score_parts": c.score_parts, "weights": W, "excerpt": excerpt, "disagree": disagree,
            "corroborating": corro, "theses": [dict(id=i, title=t, status=st, role=r) for i, t, st, r in theses],
            "valid_from": c.valid_from, "valid_to": c.valid_to, "superseded_by": c.superseded_by}


FILTER_KEYS = ("decision", "status", "layer", "tier", "channel", "evidence_class", "entity", "metric_key", "q", "date_from", "date_to")


def conditions_from(params: dict):
    """Saved-search params -> SQL conditions, identical to GET /claims (alerts evaluate exactly what the user saw)."""
    p = {k: params.get(k) or "" for k in FILTER_KEYS}
    df = date.fromisoformat(p["date_from"]) if p["date_from"] else None
    dt = date.fromisoformat(p["date_to"]) if p["date_to"] else None
    return _filters(p["decision"], p["layer"], p["tier"], p["channel"], p["evidence_class"], str(p["entity"]),
                    p["metric_key"], p["q"], df, dt, p["status"])

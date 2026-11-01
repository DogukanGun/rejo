"""One item, full text, with every claim extracted from it located by character offset (the source viewer)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.db import Claim, Item, Source, get_session
from rejo.evidence.extract import locate

router = APIRouter()


@router.get("/items/{iid}")
async def item(iid: int, s: AsyncSession = Depends(get_session)):
    row = (await s.execute(select(Item, Source).join(Source, Source.id == Item.source_id).where(Item.id == iid))).first()
    if not row:
        raise HTTPException(404)
    it, src = row
    text = f"{it.title}\n\n{it.body}"
    claims = (await s.scalars(select(Claim).where(Claim.item_id == iid).order_by(Claim.quote_start))).all()
    spans = []
    for c in claims:
        # Re-locate exactly against this text (quote_start is approximate after whitespace normalisation).
        start = text.lower().find(c.quote.lower()[:80]) if c.quote else -1
        if start < 0:
            start = locate(c.quote, text) or c.quote_start
        spans.append({"claim_id": c.id, "start": start, "end": min(len(text), start + len(c.quote)), "text": c.text,
                      "decision": c.decision, "score": c.score, "as_of": c.as_of})
    return {"id": it.id, "title": it.title, "url": it.url, "kind": it.kind, "author": it.author,
            "published_at": it.published_at, "fetched_at": it.fetched_at, "text": text, "claims": spans,
            "source": {"id": src.id, "name": src.name, "channel": src.channel, "tier": src.tier}}

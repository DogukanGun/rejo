"""Assign industries/stages to entities and backfill claims (sectors, industries, stage) from what is already stored.
Pure SQL + the static table; no model calls. Safe to re-run."""

from __future__ import annotations

from sqlalchemy import text

from rejo.db import session
from rejo.industry.chains import LAYER_STAGE, industry_of, stage_of


async def entities() -> int:
    n = 0
    async with session() as s:
        rows = (await s.execute(text("SELECT id, sector, sub_industry FROM entities WHERE sector IS NOT NULL"))).all()
        for eid, sec, sub in rows:
            ind = industry_of(sec, sub)
            await s.execute(text("UPDATE entities SET industry = :i, stage = :st WHERE id = :e"),
                            {"i": ind.slug if ind else None, "st": stage_of(sec, sub), "e": eid})
            n += 1
        await s.commit()
    return n


async def claims() -> dict:
    """sectors/industries from the claim's companies; stage from old AI layers, else from the first company's default."""
    async with session() as s:
        r1 = await s.execute(text("""
            UPDATE claims c SET
              sectors = ARRAY(SELECT DISTINCT x FROM unnest(c.sectors || coalesce(sub.secs, '{}')) x WHERE x IS NOT NULL),
              industries = ARRAY(SELECT DISTINCT x FROM unnest(c.industries || coalesce(sub.inds, '{}')) x WHERE x IS NOT NULL)
            FROM (SELECT c2.id, array_agg(DISTINCT e.sector) secs, array_agg(DISTINCT e.industry) inds
                  FROM claims c2 JOIN entities e ON e.id = ANY(c2.entity_ids) GROUP BY c2.id) sub
            WHERE sub.id = c.id"""))
        case = " ".join(f"WHEN layers[1] = '{k}' THEN '{v}'" for k, v in LAYER_STAGE.items())
        # Old AI-stack layers mean the AI-infrastructure chain only where that is what the claim is about: it names no
        # company outside that industry, or one of its companies is in it. Numeric claims (filings, market data) carried
        # a hard-coded layer and are left to their companies' industries.
        r2 = await s.execute(text(f"""UPDATE claims SET stage = CASE {case} END,
                industries = CASE WHEN 'ai-infrastructure' = ANY(industries) THEN industries ELSE industries || '{{ai-infrastructure}}'::text[] END
            WHERE stage IS NULL AND cardinality(layers) > 0 AND source_id NOT IN ('rejo:sec-xbrl', 'rejo:market-data', 'rejo:company-signals')
              AND (cardinality(industries) = 0 OR 'ai-infrastructure' = ANY(industries))"""))
        r3 = await s.execute(text("""UPDATE claims c SET stage = e.stage FROM entities e
            WHERE c.stage IS NULL AND e.id = c.entity_ids[1] AND e.stage IS NOT NULL"""))
        await s.commit()
    return {"sectors": r1.rowcount, "from_layers": r2.rowcount, "from_entity": r3.rowcount}


async def run() -> dict:
    return {"entities": await entities(), **await claims()}


if __name__ == "__main__":
    import asyncio

    print(asyncio.run(run()))

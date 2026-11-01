"""The change inbox: what changed that matters to you, ranked, with done / dismiss / snooze / correct."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from rejo.inbox import rank

router = APIRouter(tags=["inbox"])


@router.get("/inbox")
async def inbox(limit: int = Query(60, le=200)):
    items = await rank.items(limit)
    return {"items": items, "n": len(items)}


class ActionIn(BaseModel):
    ref: str
    kind: str
    action: str
    reason: str | None = None
    note: str = ""
    target: dict | None = None
    snooze_days: int = 3


@router.post("/inbox/actions")
async def act(body: ActionIn):
    return await rank.act(body.ref, body.kind, body.action, body.reason, body.note, body.target, body.snooze_days)


@router.get("/quality")
async def quality():
    """Product quality measured from the data, not claimed: path completeness, stale and inferred links, outcome
    definitions, calibration and how useful the inbox has been."""
    from sqlalchemy import text

    from rejo.auth import oid, uid
    from rejo.db import session
    from rejo.supplychain.quality import STALE_DAYS
    from rejo.thesis.access import VISIBLE_SQL

    async with session() as s:
        ev = (await s.execute(text("""SELECT count(*), count(*) FILTER (WHERE claim_id IS NOT NULL OR kind IN ('earnings','move'))
            FROM transmission_events WHERE day > current_date - 30 AND kind <> 'upcoming'"""))).one()
        hops = (await s.execute(text("""
            SELECT count(*), count(*) FILTER (WHERE NOT EXISTS (
                SELECT 1 FROM jsonb_array_elements(i.paths->0->'hops') h
                WHERE coalesce(h->'receipt'->>'quote', '') = '' AND coalesce(h->'receipt'->>'note', '') = ''))
            FROM transmission_impacts i JOIN transmission_events e ON e.id = i.event_id WHERE e.day > current_date - 30"""))).one()
        sup = (await s.execute(text(f"""SELECT count(*) FILTER (WHERE status = 'verified'),
            count(*) FILTER (WHERE status = 'verified' AND (last_verified IS NULL OR last_verified < now() - interval '{STALE_DAYS} days')),
            count(*) FILTER (WHERE disclosure = 'direct'), count(*) FILTER (WHERE disclosure = 'reverse'),
            count(*) FILTER (WHERE disclosure = 'third_party'), count(*) FILTER (WHERE status = 'disputed')
            FROM supply_relations"""))).one()
        links = (await s.execute(text("""SELECT count(*), count(*) FILTER (WHERE disclosure = 'inferred'),
            count(*) FILTER (WHERE disputed) FROM entity_links"""))).one()
        th = (await s.execute(text("""SELECT count(*), count(*) FILTER (WHERE t.outcome IS NOT NULL)
            FROM theses t WHERE t.superseded_by IS NULL AND t.status NOT IN ('failed','rejected') AND """ + VISIBLE_SQL),
            {"uid": uid(), "oid": oid()})).one()
        acts = dict((await s.execute(text("""SELECT action, count(*) FROM inbox_actions WHERE user_id = :u GROUP BY 1"""),
                                     {"u": uid()})).all())
        mins = (await s.execute(text("""SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM a.created_at - u.created_at) / 3600)
            FROM inbox_actions a JOIN belief_updates u ON a.ref = 'belief:' || u.id WHERE a.user_id = :u"""), {"u": uid()})).scalar()
        verdicts = dict((await s.execute(text("""SELECT verdict, count(*) FROM verifications WHERE superseded_by IS NULL GROUP BY 1"""))).all())
    pct = lambda a, b: round(a / b, 3) if b else None
    return {
        "events_with_excerpt": {"n": ev[0], "share": pct(ev[1], ev[0])},
        "impacts_with_receipt_every_hop": {"n": hops[0], "share": pct(hops[1], hops[0])},
        "supply_links": {"verified": sup[0], "stale_share": pct(sup[1], sup[0]), "direct": sup[2], "reverse": sup[3],
                         "third_party": sup[4], "disputed": sup[5], "stale_after_days": STALE_DAYS},
        "graph_links": {"n": links[0], "inferred_share": pct(links[1], links[0]), "disputed": links[2]},
        "theses": {"live": th[0], "with_defined_outcome": pct(th[1], th[0])},
        "inbox": {"actions": acts, "useful_share": pct(acts.get("done", 0), acts.get("done", 0) + acts.get("dismiss", 0)
                                                       + acts.get("correct", 0)),
                  "median_hours_to_act_on_belief_moves": round(mins, 1) if mins is not None else None},
        "verification": verdicts}

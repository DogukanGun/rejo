"""The Desk: thesis inbox, research feed ranked by thesis impact, live thesis updates.

Impact (deterministic, explainable — it is also the "why it matters" line):
  100  the claim triggered a kill fact (falsifier) on a live thesis
   70  the claim is about an entity a live thesis cites or watches
   45  the claim is about an entity on a watchlist
  + score/4 as a tiebreak inside each band
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.thesis.access import VISIBLE_SQL
from rejo.api.lens import Lens, lens_dep, thesis_ids
from rejo.auth import oid, uid
from rejo.api.routers.prices import change, history
from rejo.db import get_session
from rejo.evidence.metrics import canonical

router = APIRouter()

CHANNEL_GROUPS = {
    "filings": ["Filings & IR", "Government & market data"],
    "x": ["X"],
    "papers": ["Papers"],
    "news": ["Trade press", "Reuters", "Bloomberg", "Financial Times", "TechCrunch", "Hacker News", "Chip & semis blogs",
             "Substack", "Newsletters (non-Substack)", "Medium", "Reddit", "Podcasts", "YouTube", "Investor letters",
             "Vendor blogs", "Research houses", "GitHub & telemetry", "LinkedIn"],
    "markets": ["Prediction markets"],
}


@router.get("/desk")
async def desk(channel: str = "", hours: int = Query(72, le=24 * 30), watchlist: int | None = None,
               limit: int = Query(60, le=200), lens: Lens = Depends(lens_dep), s: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    in_lens = await thesis_ids(s, lens)
    theses = (await s.execute(text("""
        SELECT t.id, t.title, t.claim, t.status, t.confidence, t.stance, t.version, t.created_at, t.superseded_by,
               t.p, t.author, t.body->'auto' auto,
               (SELECT count(*) FROM thesis_events e WHERE e.thesis_id = t.id AND NOT e.reviewed
                  AND e.kind IN ('kill_risk','revise','strengthen')) open_events,
               (SELECT max(e.created_at) FROM thesis_events e WHERE e.thesis_id = t.id) last_event,
               (SELECT e.detail FROM thesis_events e WHERE e.thesis_id = t.id ORDER BY e.created_at DESC LIMIT 1) last_detail
        FROM theses t WHERE """ + VISIBLE_SQL + """ ORDER BY t.created_at DESC"""), {"uid": uid(), "oid": oid()})).mappings().all()
    if in_lens is not None:
        theses = [t for t in theses if t["id"] in in_lens]
    live = [t for t in theses if t["superseded_by"] is None and t["status"] not in ("failed", "killed")]
    inbox = {
        "new": [dict(t) for t in live if now - t["created_at"] < timedelta(hours=72)],
        "active": [dict(t) for t in live if now - t["created_at"] >= timedelta(hours=72)],
        "resolved": [dict(t) for t in theses if t["superseded_by"] is not None or t["status"] in ("failed", "killed")][:20],
        # Written by rejo itself and not yet kept or dismissed.
        "auto": [dict(t) for t in live if t["author"] == "rejo-auto" and not (t["auto"] or {}).get("kept")][:8],
    }
    live_ids = [t["id"] for t in live]

    # entity -> live theses that cite or watch it
    ent_theses: dict[int, set[int]] = {}
    for eid, tid in (await s.execute(text("""
        SELECT DISTINCT e.eid, tc.thesis_id FROM thesis_claims tc JOIN claims c ON c.id = tc.claim_id
        CROSS JOIN LATERAL unnest(c.entity_ids) e(eid) WHERE tc.thesis_id = ANY(:ids)
        UNION SELECT DISTINCT e.eid, f.thesis_id FROM falsifiers f CROSS JOIN LATERAL unnest(f.entity_ids) e(eid)
        WHERE f.thesis_id = ANY(:ids)"""), {"ids": live_ids})).all():
        ent_theses.setdefault(eid, set()).add(tid)
    wl_ents: dict[int, list[str]] = {}
    for eid, name in (await s.execute(text("""
        SELECT we.entity_id, w.name FROM watchlist_entities we JOIN watchlists w ON w.id = we.watchlist_id
        WHERE (CAST(:wl AS int) IS NULL OR w.id = :wl) AND w.user_id = :u"""), {"wl": watchlist, "u": uid()})).all():
        wl_ents.setdefault(eid, []).append(name)
    triggered = {r[0]: r for r in (await s.execute(text("""
        SELECT e.claim_id, e.thesis_id, e.kind, f.description FROM thesis_events e JOIN falsifiers f ON f.id = e.falsifier_id
        WHERE e.claim_id IS NOT NULL AND e.thesis_id = ANY(:ids)"""), {"ids": live_ids})).all()}
    titles = {t["id"]: t["title"] for t in theses}

    chans = CHANNEL_GROUPS.get(channel)
    rows = (await s.execute(text("""
        SELECT c.id, c.text, c.quote, c.as_of, c.decision, c.score, c.evidence_class, c.entity_ids, c.entities,
               c.metric_key, c.value, c.unit, c.item_id, c.created_at,
               src.id src_id, src.name src_name, src.channel, coalesce(src.tier,'U') tier,
               i.kind item_kind, i.url, i.published_at
        FROM claims c JOIN sources src ON src.id = c.source_id JOIN items i ON i.id = c.item_id
        WHERE c.created_at > :since AND c.decision IN ('act','investigate') AND c.superseded_by IS NULL
          AND (CAST(:chans AS text[]) IS NULL OR src.channel = ANY(:chans))
          AND (CAST(:wl AS int) IS NULL OR c.entity_ids && (SELECT coalesce(array_agg(entity_id), '{}') FROM watchlist_entities WHERE watchlist_id = :wl))
          AND (CAST(:lids AS int[]) IS NULL OR c.entity_ids && CAST(:lids AS int[]))
        ORDER BY c.created_at DESC LIMIT 1500"""),
        {"since": now - timedelta(hours=hours), "chans": chans, "wl": watchlist, "lids": lens.ids})).mappings().all()
    names = {}
    if rows:
        all_ids = {e for r in rows for e in (r["entity_ids"] or [])}
        names = dict((await s.execute(text("SELECT id, name FROM entities WHERE id = ANY(:ids)"), {"ids": list(all_ids)})).all())
    feed = []
    for r in rows:
        why, band = None, 0
        if r["id"] in triggered:
            _, tid, kind, desc = triggered[r["id"]]
            why, band = f"{kind.replace('_', ' ').capitalize()} on thesis #{tid} — kill fact: {desc}", 100
        else:
            hit = [(e, t) for e in (r["entity_ids"] or []) for t in ent_theses.get(e, ())]
            if hit:
                e, t = hit[0]
                why, band = f"Touches thesis #{t} “{titles.get(t, '')}” through {names.get(e, 'an entity')}", 70
            else:
                wl = [(e, w) for e in (r["entity_ids"] or []) for w in wl_ents.get(e, [])]
                if wl:
                    why, band = f"{names.get(wl[0][0], 'Entity')} is on your watchlist “{wl[0][1]}”", 45
        impact = band + (r["score"] or 0) / 4
        feed.append({**dict(r), "entity_names": [names.get(e, "") for e in (r["entity_ids"] or [])],
                     "why": why, "impact": round(impact, 1), "band": band})
    feed.sort(key=lambda x: (-x["band"], -(x["score"] or 0), -x["created_at"].timestamp()))

    # Kill-fact proximity: latest reading of each falsifier's metric for its entities.
    fals = (await s.execute(text("""
        SELECT f.id, f.thesis_id, f.description, f.metric, f.comparator, f.threshold, f.effect, f.status, f.entity_ids
        FROM falsifiers f WHERE f.thesis_id = ANY(:ids) AND f.status <> 'retired' ORDER BY f.thesis_id, f.id"""),
        {"ids": live_ids})).mappings().all()
    prox = []
    for f in fals:
        reading = None
        if f["metric"]:
            key, _ = canonical(f["metric"])
            reading = (await s.execute(text("""
                SELECT id, value, unit, as_of, text FROM claims WHERE metric_key = :k AND value IS NOT NULL
                  AND (cardinality(CAST(:e AS int[])) = 0 OR entity_ids && CAST(:e AS int[]))
                ORDER BY as_of DESC, id DESC LIMIT 2"""), {"k": key, "e": f["entity_ids"] or []})).mappings().all()
        state, direction = ("triggered" if f["status"] == "triggered" else "holding"), None
        if reading and f["threshold"] is not None and f["comparator"]:
            v = reading[0]["value"]
            dist = (v - f["threshold"]) if f["comparator"] in (">", ">=") else (f["threshold"] - v)
            if state != "triggered":
                state = "approaching" if dist > -abs(f["threshold"] or 1) * 0.25 else "holding"
            if len(reading) > 1:
                prev = reading[1]["value"]
                pdist = (prev - f["threshold"]) if f["comparator"] in (">", ">=") else (f["threshold"] - prev)
                direction = "approaching" if dist > pdist else "moving away"
        prox.append({**dict(f), "state": state, "direction": direction,
                     "reading": dict(reading[0]) if reading else None, "thesis_title": titles.get(f["thesis_id"])})

    # Tickers of entities that live theses touch, with 30d move.
    tick_rows = (await s.execute(text("SELECT id, name, ticker FROM entities WHERE ticker IS NOT NULL AND id = ANY(:ids)"),
                                 {"ids": list(ent_theses)})).all()
    tickers = []
    for eid, name, tk in tick_rows[:12]:
        pts = await history(tk, "3mo")
        tickers.append({"entity_id": eid, "name": name, "ticker": tk, "last": pts[-1]["close"] if pts else None,
                        "change_1d": change(pts, 1), "change_30d": change(pts, 21),
                        "spark": [p["close"] for p in pts[-30:]], "theses": sorted(ent_theses.get(eid, []))})
    activity = (await s.execute(text("""
        SELECT 'thesis_event' kind, e.created_at at, e.thesis_id ref, e.kind || ' · ' || coalesce(e.match,'') label FROM thesis_events e
        UNION ALL SELECT 'fetch', max(r.started_at), NULL, count(*) || ' source fetches, ' || sum(r.n_new) || ' new items'
          FROM fetch_runs r WHERE r.started_at > now() - interval '24 hours'
        ORDER BY at DESC NULLS LAST LIMIT 12"""))).mappings().all()
    return {"lens": lens.as_dict(), "inbox": inbox, "feed": feed[:limit], "feed_total": len(feed), "kill_facts": prox, "tickers": tickers,
            "activity": [dict(a) for a in activity if a["at"]], "channels": list(CHANNEL_GROUPS)}

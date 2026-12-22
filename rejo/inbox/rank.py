"""Inbox candidates, ranking and actions. See rejo/inbox/__init__.py for the scoring rule."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from rejo.auth import oid, person, uid
from rejo.db import InboxAction, ReviewItem, session
from rejo.thesis.access import OURS_SQL, VISIBLE_SQL

WINDOW_DAYS = 14
REASONS = {"wrong_company", "not_this_assumption", "wrong_link", "known", "not_relevant", "other"}


def recency(at: datetime, now: datetime) -> float:
    return math.exp(-max(0.0, (now - at).total_seconds() / 86400) / 7)


async def _context(s) -> dict:
    u = uid()
    pos = {r[0]: (r[1], r[2] or 0) for r in (await s.execute(text(
        "SELECT entity_id, side, weight FROM book_positions WHERE user_id = :u"), {"u": u})).all()}
    gross = sum(abs(w) for _, w in pos.values()) or 1.0
    watch = {r[0] for r in (await s.execute(text("""SELECT we.entity_id FROM watchlist_entities we
        JOIN watchlists w ON w.id = we.watchlist_id WHERE w.user_id = :u"""), {"u": u})).all()}
    mine_ents, house_ents = set(), set()
    for eid, mine in (await s.execute(text("""
        SELECT DISTINCT x.eid, """ + OURS_SQL + """ FROM theses t
        JOIN pillars p ON p.thesis_id = t.id CROSS JOIN LATERAL unnest(p.entity_ids) x(eid)
        WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review','draft') AND """ + VISIBLE_SQL),
            {"uid": u, "oid": oid()})).all():
        (mine_ents if mine else house_ents).add(eid)
    acted = {r[0]: (r[1], r[2]) for r in (await s.execute(text(
        "SELECT ref, action, until FROM inbox_actions WHERE user_id = :u"), {"u": u})).all()}
    fb: dict[str, list[int]] = {}
    for kind, action, n in (await s.execute(text("""SELECT kind, action, count(*) FROM inbox_actions
        WHERE user_id = :u AND action IN ('done','dismiss') GROUP BY 1, 2"""), {"u": u})).all():
        fb.setdefault(kind, [0, 0])[0 if action == "done" else 1] += n
    return {"pos": pos, "gross": gross, "watch": watch, "mine_ents": mine_ents, "house_ents": house_ents,
            "acted": acted, "fb": {k: min(1.5, max(0.5, (1 + a) / (1 + b))) for k, (a, b) in fb.items()}}


def _entity_relevance(ctx: dict, ents: list[int]) -> tuple[float, str]:
    best, why = 0.6, ""
    for e in ents or []:
        if e in ctx["pos"]:
            side, w = ctx["pos"][e]
            r = 2.0 + min(0.8, abs(w) / ctx["gross"] * 4)
            if r > best:
                best, why = r, f"you are {side}"
        elif e in ctx["mine_ents"] and best < 1.8:
            best, why = 1.8, "a name in your thesis"
        elif e in ctx["house_ents"] and best < 1.5:
            best, why = 1.5, "a name in a house thesis"
        elif e in ctx["watch"] and best < 1.0:
            best, why = 1.0, "on your watchlist"
    return best, why


async def items(limit: int = 60) -> list[dict]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    u = uid()
    out: list[dict] = []
    async with session() as s:
        ctx = await _context(s)
        # Belief moves: evidence changed an assumption.
        for r in (await s.execute(text("""
            SELECT u.id, u.thesis_id, u.pillar_id, u.claim_id, u.thesis_p_before, u.thesis_p_after, u.rationale, u.source, u.created_at,
                   t.title, p.text pillar, c.text claim, """ + OURS_SQL + """ mine
            FROM belief_updates u JOIN theses t ON t.id = u.thesis_id LEFT JOIN pillars p ON p.id = u.pillar_id
            LEFT JOIN claims c ON c.id = u.claim_id
            WHERE u.created_at > :since AND u.source IN ('evidence','reverify') AND t.superseded_by IS NULL AND """ + VISIBLE_SQL),
                {"since": since, "uid": u, "oid": oid()})).mappings().all():
            d = (r["thesis_p_after"] or 0) - (r["thesis_p_before"] or 0)
            out.append({"kind": "belief", "ref": f"belief:{r['id']}", "at": r["created_at"],
                        "relevance": 3.0 if r["mine"] else 1.5, "magnitude": 15 + abs(d) * 600,
                        "title": f"“{r['title']}” {r['thesis_p_before']:.0%} → {r['thesis_p_after']:.0%}",
                        "why": f"Assumption: {r['pillar'] or 'thesis'}. {r['rationale'] or ''}"[:400],
                        "open": f"pillar:{r['pillar_id']}" if r["pillar_id"] else f"claim:{r['claim_id']}",
                        "claim_id": r["claim_id"], "thesis_id": r["thesis_id"], "belief_update_id": r["id"],
                        "corrections": ["not_this_assumption", "wrong_company"] if r["mine"] else ["wrong_company"]})
        # Kill facts that fired and nobody has reviewed.
        for r in (await s.execute(text("""
            SELECT e.id, e.thesis_id, e.kind, e.detail, e.claim_id, e.created_at, f.description, t.title,
                   """ + OURS_SQL + """ mine
            FROM thesis_events e JOIN falsifiers f ON f.id = e.falsifier_id JOIN theses t ON t.id = e.thesis_id
            WHERE NOT e.reviewed AND e.kind IN ('kill_risk','revise','strengthen') AND e.created_at > :since
              AND e.detail NOT LIKE 'replay:%' AND t.superseded_by IS NULL AND """ + VISIBLE_SQL),
                {"since": since, "uid": u, "oid": oid()})).mappings().all():
            out.append({"kind": "kill_fact", "ref": f"event:{r['id']}", "at": r["created_at"],
                        "relevance": 3.0 if r["mine"] else 1.5, "magnitude": 60 if r["kind"] == "kill_risk" else 40,
                        "title": f"{r['kind'].replace('_', ' ').capitalize()} on “{r['title']}”",
                        "why": f"Kill fact: {r['description']}. {r['detail'] or ''}"[:400],
                        "open": f"claim:{r['claim_id']}" if r["claim_id"] else None, "claim_id": r["claim_id"],
                        "thesis_id": r["thesis_id"], "event_id": r["id"], "review": bool(r["mine"]),
                        "corrections": ["wrong_company"]})
        # Verdict changes on evidence the user's theses cite.
        for r in (await s.execute(text("""
            SELECT DISTINCT ON (v.id) v.id, v.claim_id, v.verdict, v.created_at, v.open_question, c.text, t.id tid, t.title, tc.role,
                   (SELECT o.verdict FROM verifications o WHERE o.superseded_by = v.id LIMIT 1) prev
            FROM verifications v JOIN claims c ON c.id = v.claim_id JOIN thesis_claims tc ON tc.claim_id = v.claim_id
            JOIN theses t ON t.id = tc.thesis_id
            WHERE v.created_at > :since AND v.superseded_by IS NULL AND t.superseded_by IS NULL
              AND v.verdict IN ('CONTRADICTED','MIXED','SUPPORTED') AND """ + VISIBLE_SQL),
                {"since": since, "uid": u, "oid": oid()})).mappings().all():
            if r["verdict"] == "SUPPORTED" and r["prev"] in (None, "SUPPORTED"):
                continue  # confirmation of what was already assumed is not news
            bad = r["verdict"] in ("CONTRADICTED", "MIXED") and r["role"] == "support"
            out.append({"kind": "verdict", "ref": f"verify:{r['id']}", "at": r["created_at"], "relevance": 2.5,
                        "magnitude": 45 if bad else 25,
                        "title": f"Evidence behind “{r['title']}” is now {r['verdict'].lower()}",
                        "why": f"{r['text']}" + (f" Open question: {r['open_question']}" if r["open_question"] else ""),
                        "open": f"claim:{r['claim_id']}", "claim_id": r["claim_id"], "thesis_id": r["tid"],
                        "corrections": ["wrong_company"]})
        # Read-across onto names that matter to the user and not yet priced.
        for r in (await s.execute(text("""
            SELECT i.id, i.target_id, t.name, t.ticker, i.gap, i.expected, i.updated_at, e.id event_id, e.title, e.entity_id,
                   i.link_class, i.paths
            FROM transmission_impacts i JOIN transmission_events e ON e.id = i.event_id JOIN entities t ON t.id = i.target_id
            WHERE i.status = 'open' AND i.updated_at > :since AND abs(coalesce(i.gap, i.expected, 0)) >= 0.005
            ORDER BY abs(coalesce(i.gap, i.expected)) DESC LIMIT 300"""), {"since": since})).mappings().all():
            rel, why = _entity_relevance(ctx, [r["target_id"]])
            if rel < 1.0:
                continue
            g = r["gap"] if r["gap"] is not None else r["expected"]
            hop = ((r["paths"] or [{}])[0].get("hops") or [{}])[0]
            out.append({"kind": "gap", "ref": f"gap:{r['id']}", "at": r["updated_at"], "relevance": rel,
                        "magnitude": min(abs(g) * 2500, 60),
                        "title": f"{r['ticker'] or r['name']} hasn't priced: {r['title'][:120]}",
                        "why": f"Reaches {r['name']} as its {r['link_class'].replace('_', ' ')}; implied {g * 100:+.1f}%"
                               + (f" · {why}" if why else ""),
                        "open": f"event:{r['event_id']}", "entity_id": r["target_id"],
                        "link_ref": (hop.get("receipt") or {}).get("link"),
                        "corrections": ["wrong_link", "wrong_company"]})
        # Company signals (insiders, stakes, executive changes) on names that matter to the user.
        for r in (await s.execute(text("""
            SELECT g.id, g.kind, g.title, g.detail, g.severity, g.entity_id, g.claim_id, g.item_id, g.created_at,
                   ARRAY(SELECT x.id FROM entities x WHERE x.id = e.id OR x.cik = e.cik) ids
            FROM company_signals g JOIN entities e ON e.id = g.entity_id
            WHERE g.created_at > :since AND g.day > :day AND g.severity >= 2
            ORDER BY g.severity DESC, g.day DESC LIMIT 200"""), {"since": since, "day": since.date()})).mappings().all():
            rel, why = _entity_relevance(ctx, r["ids"])
            if rel < 1.0:
                continue
            out.append({"kind": "signal", "ref": f"signal:{r['id']}", "at": r["created_at"], "relevance": rel,
                        "magnitude": 35 if r["severity"] == 3 else 20, "title": r["title"],
                        "why": " · ".join(x for x in (r["detail"][:260], why) if x),
                        "open": f"claim:{r['claim_id']}" if r["claim_id"] else f"item:{r['item_id']}" if r["item_id"] else None,
                        "claim_id": r["claim_id"], "entity_id": r["entity_id"], "corrections": []})
        # Alerts the user set.
        for r in (await s.execute(text("""
            SELECT ss.id, ss.name, count(*) n, max(h.claim_id) claim_id, max(h.created_at) at
            FROM alert_hits h JOIN saved_searches ss ON ss.id = h.search_id
            WHERE h.created_at > :since AND NOT h.read AND ss.user_id = :u GROUP BY ss.id, ss.name"""),
                {"since": since, "u": u})).mappings().all():
            out.append({"kind": "alert", "ref": f"alert:{r['id']}:{r['claim_id']}", "at": r["at"], "relevance": 1.2,
                        "magnitude": 18 + min(r["n"], 10), "title": f"Alert “{r['name']}”: {r['n']} new match(es)",
                        "why": "A saved search you asked to watch matched new evidence.", "open": f"claim:{r['claim_id']}",
                        "claim_id": r["claim_id"], "corrections": []})
        # Comments: a colleague mentioned you, or replied in a thread you started.
        me = person()
        for r in (await s.execute(text("""
            SELECT c.id, c.thread_id, c.body, c.created_at, c.mentions, c.lineage_id, coalesce(u.name, split_part(u.email, '@', 1)) who,
                   (SELECT t.id FROM theses t WHERE t.lineage_id = c.lineage_id AND t.superseded_by IS NULL
                     ORDER BY t.version DESC LIMIT 1) tid,
                   (SELECT t.title FROM theses t WHERE t.lineage_id = c.lineage_id ORDER BY t.version DESC LIMIT 1) title
            FROM doc_comments c LEFT JOIN users u ON u.id = c.user_id
            WHERE c.org_id = :oid AND c.user_id <> :me AND c.created_at > :since AND c.resolved_at IS NULL
              AND (:me = ANY(c.mentions) OR EXISTS (SELECT 1 FROM doc_comments f WHERE f.thread_id = c.thread_id
                   AND f.user_id = :me AND f.id < c.id))"""), {"oid": oid(), "me": me, "since": since})).mappings().all():
            if not me:
                break
            mentioned = me in (r["mentions"] or [])
            out.append({"kind": "comment", "ref": f"comment:{r['id']}", "at": r["created_at"], "relevance": 3.0 if mentioned else 2.0,
                        "magnitude": 35, "title": f"{r['who']} {'mentioned you' if mentioned else 'replied'} on “{r['title']}”",
                        "why": r["body"][:300], "open": None, "thesis_id": r["tid"], "thread_id": r["thread_id"],
                        "corrections": []})
        # Revisions waiting for the analyst; theses whose horizon has passed; new house theses.
        for r in (await s.execute(text("""
            SELECT t.id, t.title, t.created_at, t.body->>'parent_id' parent FROM theses t
            WHERE t.status = 'proposed' AND """ + OURS_SQL), {"uid": u, "oid": oid()})).mappings().all():
            out.append({"kind": "proposed", "ref": f"proposed:{r['id']}", "at": r["created_at"], "relevance": 3.0,
                        "magnitude": 50, "title": f"Revision of “{r['title']}” waits for your approval",
                        "why": "rejo drafted a new version from the evidence since the last one. Compare and approve or reject.",
                        "open": None, "thesis_id": r["id"], "corrections": []})
        for r in (await s.execute(text("""
            SELECT t.id, t.title, t.horizon, t.outcome FROM theses t
            WHERE """ + OURS_SQL + """ AND t.superseded_by IS NULL AND t.horizon < current_date
              AND t.status IN ('active','needs_review') AND NOT EXISTS (SELECT 1 FROM resolutions r WHERE r.thesis_id = t.id)"""),
                {"uid": u, "oid": oid()})).mappings().all():
            out.append({"kind": "resolve", "ref": f"resolve:{r['id']}", "at": now, "relevance": 2.0, "magnitude": 30,
                        "title": f"“{r['title']}” reached its horizon ({r['horizon']})",
                        "why": (f"Outcome: {r['outcome']}. " if r["outcome"] else "No outcome was defined. ")
                               + "Resolve it so the track record stays honest.", "open": None, "thesis_id": r["id"],
                        "corrections": []})
        for r in (await s.execute(text("""
            SELECT id, title, p, created_at, body->'auto'->>'why_now' why FROM theses
            WHERE visibility = 'house' AND superseded_by IS NULL AND created_at > :since AND status NOT IN ('failed','killed')"""),
                {"since": since})).mappings().all():
            out.append({"kind": "house_thesis", "ref": f"thesis:{r['id']}", "at": r["created_at"], "relevance": 1.0,
                        "magnitude": 25, "title": f"New house thesis: “{r['title']}” ({(r['p'] or 0):.0%})",
                        "why": r["why"] or "Enough independent evidence accumulated. Fork it to make it yours.",
                        "open": None, "thesis_id": r["id"], "corrections": []})
    # Several kill facts firing on one thesis are one decision for the analyst: keep the strongest, count the rest.
    seen: dict[int, dict] = {}
    merged = []
    for it in sorted(out, key=lambda x: -x["magnitude"]):
        if it["kind"] == "kill_fact":
            first = seen.get(it["thesis_id"])
            if first is not None:
                first["also"] = first.get("also", 0) + 1
                first.setdefault("event_ids", [first["event_id"]]).append(it["event_id"])
                continue
            seen[it["thesis_id"]] = it
        merged.append(it)
    for it in seen.values():
        if it.get("also"):
            it["title"] += f" (+{it['also']} more)"
    out = merged
    ranked = []
    for it in out:
        a = ctx["acted"].get(it["ref"])
        if a and (a[0] in ("done", "dismiss", "correct") or (a[0] == "snooze" and a[1] and a[1] > now)):
            continue
        it["score"] = round(it["relevance"] * it["magnitude"] * recency(it["at"], now) * ctx["fb"].get(it["kind"], 1.0), 2)
        ranked.append(it)
    ranked.sort(key=lambda x: -x["score"])
    return ranked[:limit]


async def act(ref: str, kind: str, action: str, reason: str | None = None, note: str = "", target: dict | None = None,
              snooze_days: int = 3) -> dict:
    """Record what the user did; a correction also fixes the thing it is about."""
    if action not in ("done", "dismiss", "snooze", "correct"):
        raise HTTPException(400, "action must be done|dismiss|snooze|correct")
    if action == "correct" and reason not in REASONS:
        raise HTTPException(400, f"reason must be one of {sorted(REASONS)}")
    target = target or {}
    out: dict = {"ok": True}
    if action == "correct":
        if reason == "not_this_assumption" and target.get("belief_update_id"):
            from rejo.thesis import review

            out["dispute"] = await review.dispute(int(target["belief_update_id"]), note or "not about this assumption")
        elif reason == "wrong_link" and target.get("link_ref"):
            from rejo.api.routers.transmission import invalidate_graph
            from rejo.transmission.path import dispute_link

            out["link"] = await dispute_link(str(target["link_ref"]), note)
            invalidate_graph()
        elif reason == "wrong_company" and target.get("claim_id"):
            async with session() as s:
                s.add(ReviewItem(kind="claim_entity", ref=f"claim:{int(target['claim_id'])}",
                                 payload={"by": uid(), "note": note[:500], "from": ref}))
                await s.commit()
            out["review"] = True
    until = datetime.now(timezone.utc) + timedelta(days=snooze_days) if action == "snooze" else None
    async with session() as s:
        st = insert(InboxAction).values(user_id=uid(), kind=kind, ref=ref, action=action, reason=reason, note=note[:1000],
                                        until=until)
        await s.execute(st.on_conflict_do_update(constraint="uq_inbox_action", set_={
            "action": action, "reason": reason, "note": note[:1000], "until": until, "created_at": datetime.now(timezone.utc)}))
        await s.commit()
    return out


async def stats() -> dict:
    """Inbox usefulness for the quality panel: what the user did with each kind of item."""
    async with session() as s:
        rows = (await s.execute(text("""SELECT kind, action, count(*) FROM inbox_actions WHERE user_id = :u GROUP BY 1, 2"""),
                                {"u": uid()})).all()
    by: dict[str, dict] = {}
    for k, a, n in rows:
        by.setdefault(k, {})[a] = n
    return by

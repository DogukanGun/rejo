"""The evidence path, end to end: a new event, the excerpt behind it, the companies it reaches (each hop with its
receipt and relationship quality), the thesis assumptions it bears on, and the user's positions it helps or hurts.

Every step carries something to open: a claim (`claim:ID`), a link's receipts (`link:s<ID>` / `link:e<SRC>-<DST>`), a
pillar (`pillar:ID`). Nothing in the chain is a bare assertion."""

from __future__ import annotations

from sqlalchemy import text

from rejo.auth import oid, uid
from rejo.db import session
from rejo.thesis.access import OURS_SQL, VISIBLE_SQL


async def chain(event_id: int, max_targets: int = 25) -> dict | None:
    async with session() as s:
        ev = (await s.execute(text("""
            SELECT e.id, e.kind, e.day, e.title, e.shock, e.direction, e.claim_id, e.meta, e.entity_id, n.name, n.ticker
            FROM transmission_events e JOIN entities n ON n.id = e.entity_id WHERE e.id = :i"""), {"i": event_id})).mappings().first()
        if ev is None:
            return None
        excerpt = None
        if ev["claim_id"]:
            c = (await s.execute(text("""SELECT c.id, c.text, c.quote, c.as_of, c.verdict, c.gate, c.status, s.name, i.url
                FROM claims c JOIN sources s ON s.id = c.source_id JOIN items i ON i.id = c.item_id WHERE c.id = :c"""),
                {"c": ev["claim_id"]})).mappings().first()
            if c:
                excerpt = {"kind": "claim", "ref": f"claim:{c['id']}", "text": c["text"], "quote": c["quote"],
                           "source": c["name"], "url": c["url"], "as_of": c["as_of"], "verdict": c["verdict"],
                           "gate": c["gate"], "status": c["status"]}
        if excerpt is None and ev["kind"] in ("earnings", "move", "upcoming"):
            m = ev["meta"] or {}
            what = (f"EPS {m.get('eps')} vs {m.get('est')} expected ({m.get('surprise'):+.1f}% surprise)" if m.get("surprise") is not None
                    else f"{m.get('sigma')}σ move vs sector" if m.get("sigma") else ev["title"])
            excerpt = {"kind": "market_record", "ref": None, "text": what,
                       "source": "Earnings and price record (market data)", "as_of": ev["day"]}
        imps = (await s.execute(text("""
            SELECT i.id, i.target_id, t.name, t.ticker, i.link_class, i.hops, i.exposure, i.expected, i.realized, i.gap,
                   i.status, i.paths
            FROM transmission_impacts i JOIN entities t ON t.id = i.target_id WHERE i.event_id = :e
            ORDER BY abs(coalesce(i.expected, 0)) DESC LIMIT :n"""), {"e": event_id, "n": max_targets})).mappings().all()
        targets = [r["target_id"] for r in imps] + [ev["entity_id"]]
        pillars = (await s.execute(text("""
            SELECT p.id, p.text, p.p, p.p_prior, p.thesis_id, t.title, t.stance, t.p tp, t.visibility, x.eid,
                   """ + OURS_SQL + """ mine
            FROM pillars p JOIN theses t ON t.id = p.thesis_id CROSS JOIN LATERAL unnest(p.entity_ids) x(eid)
            WHERE x.eid = ANY(:ids) AND t.superseded_by IS NULL AND t.status IN ('active','needs_review','draft')
              AND """ + VISIBLE_SQL), {"ids": targets, "uid": uid(), "oid": oid()})).mappings().all()
        # Kill facts on the same names count as assumptions too.
        kills = (await s.execute(text("""
            SELECT f.id, f.description, f.effect, f.thesis_id, t.title, x.eid FROM falsifiers f JOIN theses t ON t.id = f.thesis_id
            CROSS JOIN LATERAL unnest(f.entity_ids) x(eid)
            WHERE x.eid = ANY(:ids) AND f.status = 'open' AND t.superseded_by IS NULL AND """ + VISIBLE_SQL),
            {"ids": targets, "uid": uid(), "oid": oid()})).mappings().all()
        pos = (await s.execute(text("""SELECT entity_id, side, weight, book FROM book_positions
            WHERE user_id = :u AND entity_id = ANY(:ids)"""), {"u": uid(), "ids": targets})).mappings().all()
    by_pl: dict[int, list] = {}
    for p in pillars:
        by_pl.setdefault(p["eid"], []).append({
            "ref": f"pillar:{p['id']}", "pillar_id": p["id"], "text": p["text"], "p": p["p"], "thesis_id": p["thesis_id"],
            "thesis": p["title"], "stance": p["stance"], "thesis_p": p["tp"], "mine": p["mine"]})
    by_kill: dict[int, list] = {}
    for k in kills:
        by_kill.setdefault(k["eid"], []).append({"falsifier_id": k["id"], "text": k["description"], "effect": k["effect"],
                                                 "thesis_id": k["thesis_id"], "thesis": k["title"]})
    by_pos = {p["entity_id"]: p for p in pos}

    def position(eid: int, expected: float | None) -> dict | None:
        p = by_pos.get(eid)
        if p is None:
            return None
        sign = 1 if p["side"] == "long" else -1
        effect = None if expected is None else ("helps" if expected * sign > 0 else "hurts" if expected * sign < 0 else "neutral")
        return {"side": p["side"], "weight": p["weight"], "book": p["book"], "effect": effect,
                "pnl_bp": round(expected * sign * p["weight"] * 100, 1) if expected is not None and p["weight"] else None}

    steps = []
    for r in imps:
        path = (r["paths"] or [{}])[0]
        steps.append({
            "impact_id": r["id"], "entity_id": r["target_id"], "name": r["name"], "ticker": r["ticker"],
            "link_class": r["link_class"], "hops": [{**h, "ref": f"link:{(h.get('receipt') or {}).get('link')}"
                                                     if (h.get("receipt") or {}).get("link") else None}
                                                    for h in path.get("hops", [])],
            "exposure": r["exposure"], "expected": r["expected"], "realized": r["realized"], "gap": r["gap"],
            "status": r["status"], "assumptions": by_pl.get(r["target_id"], []), "kill_facts": by_kill.get(r["target_id"], []),
            "position": position(r["target_id"], r["expected"])})
    src_pos = position(ev["entity_id"], ev["shock"])
    complete = [st for st in steps if all((h.get("receipt") or {}).get("quote") or (h.get("receipt") or {}).get("note")
                                          for h in st["hops"])]
    return {"event": {"id": ev["id"], "kind": ev["kind"], "day": ev["day"], "title": ev["title"], "shock": ev["shock"],
                      "entity_id": ev["entity_id"], "name": ev["name"], "ticker": ev["ticker"]},
            "excerpt": excerpt, "source_assumptions": by_pl.get(ev["entity_id"], []),
            "source_kill_facts": by_kill.get(ev["entity_id"], []), "source_position": src_pos, "steps": steps,
            "coverage": {"targets": len(steps), "with_receipt_every_hop": len(complete),
                         "touch_assumptions": sum(1 for st in steps if st["assumptions"] or st["kill_facts"]),
                         "touch_positions": sum(1 for st in steps if st["position"])}}


async def link(ref: str) -> dict | None:
    """A link's receipts and quality: `s<id>` is a supply relation, `e<src>-<dst>` an entity link."""
    from rejo.supplychain.quality import label, stale

    async with session() as s:
        if ref.startswith("s") and ref[1:].isdigit():
            r = (await s.execute(text("""SELECT r.*, b.name buyer, sp.name supplier FROM supply_relations r
                JOIN entities b ON b.id = r.buyer_id JOIN entities sp ON sp.id = r.supplier_id WHERE r.id = :i"""),
                {"i": int(ref[1:])})).mappings().first()
            if r is None:
                return None
            return {"kind": "supply", "ref": f"link:{ref}", "id": r["id"], "supplier_id": r["supplier_id"], "buyer_id": r["buyer_id"],
                    "supplier": r["supplier"], "buyer": r["buyer"], "relation": r["relation"], "what": r["what"],
                    "category": r["category"], "importance": r["importance"], "share": r["share"], "status": r["status"],
                    "disclosure": r["disclosure"], "label": label(r["disclosure"], r["status"]), "disclosed_by": r["disclosed_by"],
                    "source_date": r["source_date"], "effective_from": r["effective_from"], "effective_to": r["effective_to"],
                    "first_seen": r["first_seen"], "last_verified": r["last_verified"], "stale": stale(r["last_verified"]),
                    "evidence": r["evidence"]}
        if ref.startswith("e") and "-" in ref:
            a, b = ref[1:].split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                return None
            rows = (await s.execute(text("""SELECT l.*, x.name src_name, y.name dst_name FROM entity_links l
                JOIN entities x ON x.id = l.src JOIN entities y ON y.id = l.dst
                WHERE (l.src = :a AND l.dst = :b) OR (l.src = :b AND l.dst = :a)"""), {"a": int(a), "b": int(b)})).mappings().all()
            if not rows:
                return None
            claims = (await s.execute(text("""SELECT c.id, c.text, c.quote, s.name FROM claims c JOIN sources s ON s.id = c.source_id
                WHERE c.id = ANY(:i) LIMIT 10"""), {"i": [i for r in rows for i in (r["evidence_claim_ids"] or [])]})).mappings().all()
            return {"kind": "entity_link", "ref": f"link:{ref}", "links": [{
                "id": r["id"], "src": r["src"], "dst": r["dst"], "src_name": r["src_name"], "dst_name": r["dst_name"],
                "kind": r["kind"], "origin": r["origin"], "weight": r["weight"], "note": r["note"], "disclosure": r["disclosure"],
                "label": label(r["disclosure"]), "first_seen": r["first_seen"], "last_verified": r["last_verified"],
                "disputed": r["disputed"]} for r in rows],
                "claims": [{"ref": f"claim:{c['id']}", "text": c["text"], "quote": c["quote"], "source": c["name"]} for c in claims]}
    return None


async def dispute_link(ref: str, note: str = "") -> bool:
    from rejo.db import ReviewItem

    async with session() as s:
        if ref.startswith("s") and ref[1:].isdigit():
            await s.execute(text("UPDATE supply_relations SET status = 'disputed' WHERE id = :i"), {"i": int(ref[1:])})
        elif ref.startswith("e") and "-" in ref and all(x.isdigit() for x in ref[1:].split("-", 1)):
            a, b = (int(x) for x in ref[1:].split("-", 1))
            await s.execute(text("UPDATE entity_links SET disputed = true WHERE (src = :a AND dst = :b) OR (src = :b AND dst = :a)"),
                            {"a": a, "b": b})
        else:
            return False
        s.add(ReviewItem(kind="link", ref=ref, payload={"by": uid(), "note": note[:500]}))
        await s.commit()
    return True

"""The Mind-change brief: not 1,000 items — what changed your mind, packed into the minutes you have.

Candidates since the last brief, each with an impact score and an estimated reading time:
  belief     a thesis probability moved            impact = |Δp| x 100 x exposure
  kill_fact  a falsifier fired                      impact = 70 x exposure
  ripple     read-across into your coverage         impact = strength x 45 x exposure  (signed, with lag)
  filing     risk-factor language changed           impact = 20 + (1 - similarity) x 60 (lazy prices)
  contradiction  sources disagree on a covered name impact = 28
  alert      a saved search matched                 impact = 18
  earnings   a covered company reported (8-K 2.02)  impact = 55
  channel_gap the chain disagrees with consensus     impact = min(|z|, 3) x 14 x exposure
  earnings_post a prepped print was scored           impact = 50 x exposure
  claim      act-grade evidence on coverage         impact = score / 3
exposure: open position 2.0 > live thesis 1.5 > watchlist 1.0. Feedback ('noise' / 'useful') adjusts each kind's
weight, bounded [0.5, 1.6]. Greedy pack by impact until the budget is spent. If nothing clears the floor, the brief
says so — "nothing material changed" is an answer.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text

from rejo.auth import oid, uid
from rejo.db import Brief, BriefItem, session
from rejo.thesis.access import VISIBLE_SQL

SECONDS = {"unpriced_gap": 40, "channel_gap": 45, "earnings_post": 60, "new_thesis": 120, "belief": 40, "kill_fact": 60, "ripple": 30, "filing": 90, "contradiction": 45, "alert": 20, "earnings": 60, "claim": 25, "signal": 25}
FLOOR = 12.0


async def _exposure(s) -> tuple[dict[int, float], dict[int, list[int]]]:
    exp: dict[int, float] = {}
    for (eid,) in (await s.execute(text("""SELECT we.entity_id FROM watchlist_entities we JOIN watchlists w ON w.id = we.watchlist_id
            WHERE w.user_id = :u"""), {"u": uid()})).all():
        exp[eid] = max(exp.get(eid, 0), 1.0)
    ent_theses: dict[int, list[int]] = {}
    for eid, tid, held in (await s.execute(text("""
        SELECT DISTINCT e.eid, t.id, EXISTS (SELECT 1 FROM decisions d WHERE d.thesis_id = t.id AND d.user_id = :uid
                                              AND d.action IN ('open','add')
                                              AND NOT EXISTS (SELECT 1 FROM decisions d2 WHERE d2.thesis_id = t.id AND d2.action = 'close'
                                                              AND d2.created_at > d.created_at))
        FROM theses t JOIN thesis_claims tc ON tc.thesis_id = t.id JOIN claims c ON c.id = tc.claim_id
        CROSS JOIN LATERAL unnest(c.entity_ids) e(eid) WHERE t.superseded_by IS NULL AND t.status <> 'resolved'
          AND """ + VISIBLE_SQL + """
        UNION SELECT DISTINCT e.eid, f.thesis_id, false FROM falsifiers f JOIN theses t ON t.id = f.thesis_id
        CROSS JOIN LATERAL unnest(f.entity_ids) e(eid) WHERE f.status = 'open' AND """ + VISIBLE_SQL), {"uid": uid(), "oid": oid()})).all():
        exp[eid] = max(exp.get(eid, 0), 2.0 if held else 1.5)
        ent_theses.setdefault(eid, []).append(tid)
    return exp, ent_theses


async def _weights(s) -> dict[str, float]:
    rows = (await s.execute(select(BriefItem.kind, BriefItem.feedback, func.count()).join(Brief, Brief.id == BriefItem.brief_id)
                            .where(BriefItem.feedback.in_(["useful", "noise"]), Brief.user_id == uid())
                            .group_by(BriefItem.kind, BriefItem.feedback))).all()
    agg: dict[str, list[int]] = {}
    for kind, fb, n in rows:
        a = agg.setdefault(kind, [0, 0])
        a[0 if fb == "useful" else 1] += n
    return {k: max(0.5, min(1.6, (1 + u) / (1 + n) ** 0.5 if (u or n) else 1.0)) for k, (u, n) in agg.items()}


async def candidates(since: datetime) -> list[dict]:
    out: list[dict] = []
    async with session() as s:
        exp, ent_theses = await _exposure(s)
        w = await _weights(s)
        names = dict((await s.execute(text("SELECT id, name FROM entities"))).all())
        titles = dict((await s.execute(text("SELECT id, title FROM theses"))).all())

        # Belief moves, aggregated per thesis.
        for tid, n, p0, p1, cid in (await s.execute(text("""
            SELECT u.thesis_id, count(*), (array_agg(u.thesis_p_before ORDER BY u.created_at))[1],
                   (array_agg(u.thesis_p_after ORDER BY u.created_at DESC))[1],
                   (array_agg(u.claim_id ORDER BY abs(u.log_lr) DESC))[1]
            FROM belief_updates u WHERE u.created_at > :since AND u.source <> 'replay' GROUP BY u.thesis_id"""), {"since": since})).all():
            d = (p1 or 0) - (p0 or 0)
            out.append({"kind": "belief", "ref": f"thesis:{tid}", "impact": abs(d) * 100 * 1.5,
                        "headline": f"“{titles.get(tid, '')}”: {p0:.0%} → {p1:.0%}",
                        "why": f"{n} piece(s) of evidence moved this thesis {'up' if d > 0 else 'down'}; biggest mover is claim C{cid}.",
                        "payload": {"thesis_id": tid, "p_before": p0, "p_after": p1, "claim_id": cid}})
        # Theses rejo wrote by itself because the evidence piled up.
        for tid, title, p, why, rev in (await s.execute(text("""
            SELECT id, title, p, body->'auto'->>'why_now', body->'auto'->>'revision_of' FROM theses
            WHERE created_at > :since AND author = 'rejo-auto' AND superseded_by IS NULL
              AND status NOT IN ('failed', 'killed')"""), {"since": since})).all():
            out.append({"kind": "new_thesis", "ref": f"thesis:{tid}", "impact": 60 if not rev else 50,
                        "headline": f"{'Revised' if rev else 'New'} thesis from rejo: “{title}” ({(p or 0):.0%})",
                        "why": why or "Enough independent evidence accumulated to write a thesis.",
                        "payload": {"thesis_id": tid, "p": p, "revision_of": rev}})
        # Kill facts.
        for eid_, tid, kind, desc, cid in (await s.execute(text("""
            SELECT e.id, e.thesis_id, e.kind, f.description, e.claim_id FROM thesis_events e JOIN falsifiers f ON f.id = e.falsifier_id
            WHERE e.created_at > :since AND e.kind IN ('kill_risk','revise','strengthen')
              AND e.detail NOT LIKE 'replay:%'"""), {"since": since})).all():
            out.append({"kind": "kill_fact", "ref": f"thesis:{tid}", "impact": 70 if kind == "kill_risk" else 45,
                        "headline": f"{kind.replace('_', ' ').capitalize()} on “{titles.get(tid, '')}”",
                        "why": f"Kill fact: {desc}", "payload": {"thesis_id": tid, "claim_id": cid, "event_id": eid_}})
        # Ripples into coverage, one per (target, claim) strongest.
        for rid, cid, frm, to, sign, strength, lag, corr, expl, ctext in (await s.execute(text("""
            SELECT r.id, r.claim_id, r.from_entity, r.to_entity, r.sign, r.strength, r.lag_days, r.lag_corr, r.explanation, c.text
            FROM ripples r JOIN claims c ON c.id = r.claim_id WHERE r.created_at > :since AND r.to_entity = ANY(:cov)
            ORDER BY r.strength DESC LIMIT 200"""), {"since": since, "cov": list(exp)})).all():
            arrow = {1: "positive for", -1: "negative for", 0: "relevant to"}[sign]
            lagtxt = f" Historically this link prices over ~{lag} trading day(s) (corr {corr:.2f})." if lag and corr and corr > 0.12 else ""
            out.append({"kind": "ripple", "ref": f"claim:{cid}", "impact": strength * 32 * exp.get(to, 1.0),
                        "headline": f"Read-across: {names.get(frm)} news is {arrow} {names.get(to)}",
                        "why": f"{ctext} — {expl}.{lagtxt}", "payload": {"ripple_id": rid, "claim_id": cid, "to_entity": to, "sign": sign}})
        # Filing language changes on covered tickers.
        cov_t = [t for (t,) in (await s.execute(text("SELECT ticker FROM entities WHERE ticker IS NOT NULL AND id = ANY(:c)"), {"c": list(exp)})).all()]
        for fid, tk, form, sim, added, item_id in (await s.execute(text("""
            SELECT id, ticker, form, similarity, jsonb_array_length(added), item_id FROM filing_diffs
            WHERE created_at > :since AND similarity < 0.9 AND ticker = ANY(:t)"""), {"since": since, "t": cov_t})).all():
            out.append({"kind": "filing", "ref": f"item:{item_id}", "impact": 20 + (1 - sim) * 60,
                        "headline": f"{tk} rewrote {1 - sim:.0%} of its {form} risk factors",
                        "why": f"{added} new risk sentences vs the prior {form}. Language changes in filings are slowly priced (Lazy Prices).",
                        "payload": {"filing_diff_id": fid, "item_id": item_id, "ticker": tk}})
        # Contradictions on covered names.
        for xid, a, b, detail, ents in (await s.execute(text("""
            SELECT x.id, x.claim_a, x.claim_b, x.detail, ca.entity_ids FROM contradictions x JOIN claims ca ON ca.id = x.claim_a
            WHERE x.created_at > :since AND ca.entity_ids && :cov AND NOT x.resolved LIMIT 30"""), {"since": since, "cov": list(exp)})).all():
            who = ", ".join(names.get(e, "") for e in ents[:2])
            out.append({"kind": "contradiction", "ref": f"claim:{a}", "impact": 28,
                        "headline": f"Sources disagree on {who}: {detail}", "why": "Two independent sources report different values for the same quantity.",
                        "payload": {"contradiction_id": xid, "claim_a": a, "claim_b": b}})
        # Alerts.
        for name, n, cid in (await s.execute(text("""
            SELECT ss.name, count(*), max(h.claim_id) FROM alert_hits h JOIN saved_searches ss ON ss.id = h.search_id
            WHERE h.created_at > :since AND NOT h.read AND ss.user_id = :u GROUP BY ss.name"""), {"since": since, "u": uid()})).all():
            out.append({"kind": "alert", "ref": f"claim:{cid}", "impact": 18, "headline": f"Alert “{name}”: {n} new match(es)",
                        "why": "A saved search you asked to watch matched new evidence.", "payload": {"claim_id": cid}})
        # Earnings prints (8-K item 2.02) on covered tickers.
        for iid, title, tk in (await s.execute(text("""
            SELECT i.id, i.title, i.meta->>'ticker' FROM items i WHERE i.kind = 'filing' AND i.fetched_at > :since
              AND i.meta->>'form' = '8-K' AND i.body ILIKE '%2.02%' AND i.meta->>'ticker' = ANY(:t)"""), {"since": since, "t": cov_t})).all():
            out.append({"kind": "earnings", "ref": f"item:{iid}", "impact": 55, "headline": f"{tk} reported results",
                        "why": "Earnings mode: check the kill facts and pillar metrics on this name's theses.", "payload": {"item_id": iid, "ticker": tk}})
        # Company signals: insiders, stakes, executive and auditor changes on covered names.
        for eid, title, detail, sev, cid, kind in (await s.execute(text("""
            SELECT DISTINCT ON (g.severity, g.day, g.id) c.id, g.title, g.detail, g.severity, g.claim_id, g.kind
            FROM company_signals g JOIN entities e ON e.id = g.entity_id
            JOIN entities c ON c.id = ANY(:cov) AND (c.id = e.id OR c.cik = e.cik)
            WHERE g.created_at > :since AND g.day > :day AND g.severity >= 2
            ORDER BY g.severity DESC, g.day DESC, g.id LIMIT 40"""), {"since": since, "day": since.date() - timedelta(days=7), "cov": list(exp)})).all():
            out.append({"kind": "signal", "ref": f"claim:{cid}" if cid else f"entity:{eid}",
                        "impact": (36 if sev == 3 else 20) * max(exp.get(eid, 0.5), 0.5), "headline": title,
                        "why": detail[:260] or "Computed from an SEC filing.", "payload": {"entity_id": eid, "claim_id": cid, "signal": kind}})
        # Channel gaps: the chain says a covered name's quarter differs from consensus by more than the model's error.
        for eid, tk, q, gap, z, implied, cons in (await s.execute(text("""
            SELECT DISTINCT ON (entity_id) entity_id, ticker, quarter, gap, z, implied, consensus FROM channel_checks
            WHERE created_at > :since AND status = 'ok' AND abs(z) >= 1.5 AND (backtest->>'beats_naive')::float >= 0.6
              AND backtest->>'caution' IS NULL ORDER BY entity_id, as_of DESC"""), {"since": since})).all():
            e = exp.get(eid, 0.5)
            out.append({"kind": "channel_gap", "ref": f"entity:{eid}", "impact": min(abs(z), 3) * 14 * e,
                        "headline": f"{tk}: the chain implies {q} revenue {gap * 100:+.1f}% vs consensus",
                        "why": f"Suppliers/customers/peers imply {implied / 1e9:.2f}B against {cons / 1e9:.2f}B consensus ({z:+.1f} backtest errors).",
                        "payload": {"entity_id": eid, "gap": gap, "z": z}})
        # Unpriced read-across: an event reached a linked name that has not moved its share yet.
        held = {e: side for e, side in (await s.execute(text("SELECT entity_id, side FROM book_positions WHERE user_id = :u"),
                                                         {"u": uid()})).all()}
        for iid, tid, ttk, src, gap_, exp_, title, cls in (await s.execute(text("""
            SELECT i.id, i.target_id, t.ticker, s.name, i.gap, i.expected, e.title, i.link_class
            FROM transmission_impacts i JOIN transmission_events e ON e.id = i.event_id JOIN entities t ON t.id = i.target_id
            JOIN entities s ON s.id = e.entity_id
            WHERE i.status = 'open' AND i.updated_at > :since AND abs(i.gap) >= 0.005 ORDER BY abs(i.gap) DESC LIMIT 20"""), {"since": since})).all():
            e = 2.0 if tid in held else exp.get(tid, 0.5)
            out.append({"kind": "unpriced_gap", "ref": f"entity:{tid}", "impact": min(abs(gap_) * 2500, 60) * e,
                        "headline": f"{ttk} hasn't priced {src}: link implies {exp_ * 100:+.1f}%, gap {gap_ * 100:+.1f}%",
                        "why": f"{title[:160]} · reaches {ttk} as its {cls.replace('_', ' ')}" + (f" · you are {held[tid]} {ttk}" if tid in held else ""),
                        "payload": {"impact_id": iid, "entity_id": tid}})
        # Post-mortems: a prepped print was scored against consensus and our bar.
        for eid, tk, post in (await s.execute(text("""
            SELECT entity_id, ticker, data->'post' FROM earnings_preps WHERE stage = 'post' AND updated_at > :since"""), {"since": since})).all():
            vc, vb = post.get("vs_consensus"), post.get("vs_bar")
            out.append({"kind": "earnings_post", "ref": f"entity:{eid}", "impact": 50 * max(exp.get(eid, 0.5), 1.0),
                        "headline": f"{tk} {post.get('verdict_consensus') or 'reported'}: revenue {vc * 100:+.1f}% vs consensus" if vc is not None else f"{tk} reported",
                        "why": (f"Our chain bar was {vb * 100:+.1f}% off; " if vb is not None else "") + f"{len(post.get('theses') or [])} thesis(es) moved.",
                        "payload": {"entity_id": eid, **{k: post.get(k) for k in ('vs_consensus', 'vs_bar', 'verdict_consensus')}}})
        # Act-grade evidence on coverage not already represented.
        for cid, ctext, sc, ents in (await s.execute(text("""
            SELECT id, text, score, entity_ids FROM claims WHERE created_at > :since AND decision = 'act' AND entity_ids && :cov
              AND status IS DISTINCT FROM 'unverified' AND coalesce(metric_key, '') NOT IN ('market_prob', 'risk_factor_change')
            ORDER BY score DESC LIMIT 40"""), {"since": since, "cov": list(exp)})).all():
            e = max(exp.get(x, 0) for x in ents)
            out.append({"kind": "claim", "ref": f"claim:{cid}", "impact": (sc or 0) / 3 * e / 1.5, "headline": ctext,
                        "why": f"Act-grade evidence on {', '.join(names.get(x, '') for x in ents[:3])}.", "payload": {"claim_id": cid}})
        vis = {i for (i,) in (await s.execute(text("SELECT t.id FROM theses t WHERE " + VISIBLE_SQL), {"uid": uid(), "oid": oid()})).all()}
    # Another user's private thesis never reaches this user's brief.
    out = [c for c in out if (c.get("payload") or {}).get("thesis_id") is None or c["payload"]["thesis_id"] in vis]
    for c in out:
        c["impact"] = round(c["impact"] * w.get(c["kind"], 1.0), 2)
        c["seconds"] = SECONDS[c["kind"]]
    # One item per ref, best impact wins.
    best: dict[str, dict] = {}
    for c in sorted(out, key=lambda x: -x["impact"]):
        best.setdefault(f'{c["kind"]}|{c["ref"]}', c)
    return sorted(best.values(), key=lambda x: -x["impact"])


async def ref_entities(s, refs: list[str]) -> dict[str, set[int]]:
    """Companies behind each brief reference (thesis / claim / item / entity), for the lens and the industry tags."""
    out: dict[str, set[int]] = {r: set() for r in refs}
    by: dict[str, list[int]] = {}
    for r in refs:
        k, _, v = r.partition(":")
        if v.isdigit():
            by.setdefault(k, []).append(int(v))
    if by.get("entity"):
        for i in by["entity"]:
            out[f"entity:{i}"].add(i)
    if by.get("claim"):
        for cid, ents in (await s.execute(text("SELECT id, entity_ids FROM claims WHERE id = ANY(:i)"), {"i": by["claim"]})).all():
            out[f"claim:{cid}"].update(ents or [])
    if by.get("item"):
        for iid, ents in (await s.execute(text("""SELECT item_id, array_agg(DISTINCT e) FROM claims, unnest(entity_ids) e
            WHERE item_id = ANY(:i) GROUP BY 1"""), {"i": by["item"]})).all():
            out[f"item:{iid}"].update(ents or [])
    if by.get("thesis"):
        for tid, ents in (await s.execute(text("""
            SELECT thesis_id, array_agg(DISTINCT e) FROM (
              SELECT tc.thesis_id, unnest(c.entity_ids) e FROM thesis_claims tc JOIN claims c ON c.id = tc.claim_id WHERE tc.thesis_id = ANY(:i)
              UNION ALL SELECT thesis_id, unnest(entity_ids) FROM pillars WHERE thesis_id = ANY(:i)
              UNION ALL SELECT thesis_id, unnest(entity_ids) FROM falsifiers WHERE thesis_id = ANY(:i)) x GROUP BY 1"""),
            {"i": by["thesis"]})).all():
            out[f"thesis:{tid}"].update(ents or [])
    return out


async def build(budget_min: int = 10, since: datetime | None = None, lens=None) -> dict:
    """lens: rejo.api.lens.Lens; defaults to the stored workspace lens."""
    from rejo.api.lens import current

    async with session() as s:
        last = await s.scalar(select(func.max(Brief.created_at)))
        lens = lens or await current(s)
    since = since or last or datetime.now(timezone.utc) - timedelta(hours=24)
    cands = await candidates(since)
    if not lens.all:
        async with session() as s:
            ents = await ref_entities(s, [c["ref"] for c in cands])
        cands = [c for c in cands if lens.any(ents.get(c["ref"]))]
    budget, used, picked = budget_min * 60, 0, []
    per_kind: dict[str, int] = {}
    per_target: dict[int, int] = {}
    for c in cands:
        if c["impact"] < FLOOR:
            break
        if used + c["seconds"] > budget:
            continue
        # Diversity: at most 5 read-across items, and 2 per target company, so one theme can't flood the brief.
        if c["kind"] == "ripple":
            tgt = c["payload"].get("to_entity")
            if per_kind.get("ripple", 0) >= 5 or per_target.get(tgt, 0) >= 2:
                continue
            per_target[tgt] = per_target.get(tgt, 0) + 1
        per_kind[c["kind"]] = per_kind.get(c["kind"], 0) + 1
        picked.append(c)
        used += c["seconds"]
    material = [c for c in cands if c["impact"] >= FLOOR]
    summary = (f"Coverage: {lens.label}. " if not lens.all else "") + ("Nothing material changed your coverage since the last brief." if not picked else
               f"{len(picked)} of {len(material)} material changes fit your {budget_min}-minute budget"
               + (f"; {len(material) - len(picked)} more held back." if len(material) > len(picked) else "."))
    async with session() as s:
        b = Brief(since=since, budget_min=budget_min, used_sec=used, candidates=len(cands), summary=summary, user_id=uid())
        s.add(b)
        await s.flush()
        for i, c in enumerate(picked):
            s.add(BriefItem(brief_id=b.id, rank=i + 1, kind=c["kind"], ref=c["ref"], impact=c["impact"], seconds=c["seconds"],
                            headline=c["headline"][:400], why=c["why"][:1200], payload=c["payload"]))
        await s.commit()
        bid = b.id
    return await get(bid)


async def get(brief_id: int | None = None, lens=None) -> dict | None:
    """A brief; with a lens, only its items that touch the lens. Every item carries the industries it bears on."""
    from rejo.industry.chains import BY_SLUG

    async with session() as s:
        b = await s.get(Brief, brief_id) if brief_id else await s.scalar(
            select(Brief).where(Brief.user_id == uid()).order_by(Brief.id.desc()).limit(1))
        if not b or b.user_id != uid():
            return None
        items = (await s.scalars(select(BriefItem).where(BriefItem.brief_id == b.id).order_by(BriefItem.rank))).all()
        ents = await ref_entities(s, [i.ref for i in items if i.ref])
        all_ids = sorted({e for v in ents.values() for e in v})
        ind = dict((await s.execute(text("SELECT id, industry FROM entities WHERE id = ANY(:i)"), {"i": all_ids})).all()) if all_ids else {}
    out = []
    for i in items:
        es = ents.get(i.ref or "", set())
        if lens is not None and not lens.all and not lens.any(es):
            continue
        tags = sorted({ind[e] for e in es if ind.get(e)})
        out.append({"id": i.id, "rank": i.rank, "kind": i.kind, "ref": i.ref, "impact": i.impact, "seconds": i.seconds,
                    "headline": i.headline, "why": i.why, "payload": i.payload, "feedback": i.feedback,
                    "industries": [{"slug": t, "name": BY_SLUG[t].name} for t in tags if t in BY_SLUG][:3]})
    return {"id": b.id, "created_at": b.created_at, "since": b.since, "budget_min": b.budget_min, "used_sec": b.used_sec,
            "candidates": b.candidates, "summary": b.summary, "items": out}


async def feedback(item_id: int, kind: str) -> None:
    async with session() as s:
        it = await s.get(BriefItem, item_id)
        if it and (b := await s.get(Brief, it.brief_id)) and b.user_id == uid():
            it.feedback = kind
            await s.commit()

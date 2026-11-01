"""Export a curated, non-sensitive snapshot of rejo's data for the public landing site (site/data/snapshot.json).

Read-only. Includes only aggregate numbers, public-company relationships with public receipts, one demo book, and
model outputs about listed companies. Never user books, emails, keys or private notes.

    uv run python scripts/export_snapshot.py
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text

from rejo.db import session
from rejo.industry.chains import INDUSTRIES

OUT = Path(__file__).resolve().parents[1] / "site" / "data" / "snapshot.json"
DEMO_BOOK = [("NVDA", 6, "long"), ("AVGO", 4, "long"), ("LRCX", 4, "long"), ("MU", 3, "long"), ("INTC", 3, "short"),
             ("HSY", 3, "long"), ("MDLZ", 2, "short"), ("PEP", 3, "long"), ("KO", 3, "short"), ("TSLA", 2, "short")]


def _j(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


async def q(s, sql: str, **kw) -> list[dict]:
    return [{k: _j(v) for k, v in dict(r).items()} for r in (await s.execute(text(sql), kw)).mappings().all()]


async def one(s, sql: str, **kw):
    return (await s.execute(text(sql), kw)).scalar()


async def coverage(s) -> dict:
    return {
        "companies": await one(s, "SELECT count(*) FROM entities WHERE in_universe"),
        "industries": len(INDUSTRIES),
        "sectors": 11,
        "sources": await one(s, "SELECT count(*) FROM sources WHERE resolve_status = 'resolved'"),
        "suppliers_known": await one(s, "SELECT count(DISTINCT supplier_id) FROM supply_relations WHERE status IN ('verified','cited')"),
        "verified_relations": await one(s, "SELECT count(*) FROM supply_relations WHERE status = 'verified'"),
        "claims": await one(s, "SELECT count(*) FROM claims"),
        "earnings_prints": await one(s, "SELECT count(*) FROM earnings_history WHERE eps_actual IS NOT NULL"),
        "price_years": round((await one(s, "SELECT max(day) - min(day) FROM price_daily")) / 365.25, 1),
        "companies_researched": await one(s, "SELECT count(DISTINCT entity_id) FROM research_runs WHERE tier = 1 AND status = 'done'"),
        "as_of": date.today().isoformat(),
    }


async def industries(s) -> list[dict]:
    out = []
    for ind in INDUSTRIES:
        cos = await q(s, """SELECT name, ticker, stage FROM entities WHERE in_universe AND industry = :i
            ORDER BY market_cap DESC NULLS LAST""", i=ind.slug)
        out.append({"slug": ind.slug, "name": ind.name, "sector": ind.sector, "blurb": ind.blurb, "stages": list(ind.stages),
                    "kpis": list(ind.kpis), "companies": len(cos),
                    "top": [{"name": c["name"], "ticker": c["ticker"], "stage": c["stage"]} for c in cos[:12]],
                    "by_stage": {st: [c["name"] for c in cos if c["stage"] == st][:6] for st in ind.stages}})
    return out


async def supply_web(s, ticker: str) -> dict:
    eid = await one(s, "SELECT id FROM entities WHERE ticker = :t", t=ticker)
    name = await one(s, "SELECT name FROM entities WHERE id = :e", e=eid)
    sup = await q(s, """
        SELECT e.name, e.country, r.category, r.what, r.status, r.importance, e.in_universe listed,
               CASE WHEN r.status = 'verified' THEN r.evidence->0->>'url' END receipt, r.evidence->0->>'source_kind' kind
        FROM supply_relations r JOIN entities e ON e.id = r.supplier_id
        WHERE r.buyer_id = :e AND r.status IN ('verified','cited')
        ORDER BY CASE r.status WHEN 'verified' THEN 0 ELSE 1 END, CASE r.importance WHEN 'sole' THEN 0 WHEN 'major' THEN 1 ELSE 2 END,
                 e.in_universe DESC, e.name LIMIT 60""", e=eid)
    cus = await q(s, """SELECT e.name, r.what, r.share FROM supply_relations r JOIN entities e ON e.id = r.buyer_id
        WHERE r.supplier_id = :e AND r.status IN ('verified','cited') ORDER BY r.share DESC NULLS LAST LIMIT 10""", e=eid)
    totals = (await s.execute(text("""SELECT count(*), count(*) FILTER (WHERE status = 'verified'), count(DISTINCT e.country)
        FROM supply_relations r JOIN entities e ON e.id = r.supplier_id WHERE r.buyer_id = :e AND r.status IN ('verified','cited')"""), {"e": eid})).first()
    cats = await q(s, """SELECT category, count(*) n FROM supply_relations WHERE buyer_id = :e AND status IN ('verified','cited')
        GROUP BY 1 ORDER BY 2 DESC""", e=eid)
    countries = await q(s, """SELECT coalesce(e.country, 'unknown') country, count(*) n FROM supply_relations r JOIN entities e ON e.id = r.supplier_id
        WHERE r.buyer_id = :e AND r.status IN ('verified','cited') GROUP BY 1 ORDER BY 2 DESC LIMIT 10""", e=eid)
    for x in sup:
        x["what"] = (x["what"] or "")[:90]
    return {"ticker": ticker, "name": name, "suppliers": sup, "customers": cus, "total": totals[0], "verified": totals[1],
            "countries_n": totals[2], "categories": cats, "countries": countries}


async def transmission(s) -> dict:
    ev = (await s.execute(text("""
        SELECT e.id FROM transmission_events e JOIN transmission_impacts i ON i.event_id = e.id
        WHERE e.kind = 'earnings' AND i.status IN ('open','priced','expired') AND abs(i.expected) > 0.002
        GROUP BY e.id ORDER BY count(*) FILTER (WHERE i.link_class <> 'peer') DESC, max(abs(i.expected)) DESC LIMIT 1"""))).scalar()
    head = (await q(s, """SELECT e.day, e.title, e.shock, s.name source, s.ticker source_ticker FROM transmission_events e
        JOIN entities s ON s.id = e.entity_id WHERE e.id = :e""", e=ev))[0]
    imps = await q(s, """SELECT t.name, t.ticker, i.link_class, i.exposure, i.hops, i.expected, i.realized, i.gap, i.status, i.paths, i.next_report
        FROM transmission_impacts i JOIN entities t ON t.id = i.target_id WHERE i.event_id = :e
        ORDER BY (i.link_class <> 'peer') DESC, abs(i.expected) DESC LIMIT 8""", e=ev)
    for i in imps:
        i["path"] = [{"from": h["from_name"], "to": h["to_name"], "role": h["role"], "listed": h["listed"],
                      "what": (h.get("receipt") or {}).get("what"), "url": (h.get("receipt") or {}).get("url")}
                     for h in ((i.pop("paths") or [{}])[0].get("hops") or [])]
    cal = await q(s, """SELECT link_class, "window", beta, se, n, oos_beta, oos_se, oos_n, tradable FROM transmission_calibration
        ORDER BY link_class, "window" """)
    tr = (await s.execute(text("""SELECT count(*), avg((outcome->>'caught_up')::boolean::int), avg((outcome->>'captured')::float)
        FROM transmission_impacts WHERE outcome IS NOT NULL AND abs(coalesce(gap_z, 0)) >= 1"""))).first()
    pairs = await one(s, """SELECT sum(n) FROM transmission_calibration WHERE "window" = '0-1'""")
    return {"event": head, "impacts": imps, "calibration": cal, "pairs": pairs,
            "track_record": {"n": tr[0], "hit_rate": float(tr[1] or 0), "avg_captured": float(tr[2] or 0)}}


async def book(s) -> dict:
    from rejo.transmission import book as bk, graph

    g = await graph.load()
    # Compute the x-ray for the demo book in an isolated book name; never read real users' books.
    await bk.save([{"ticker": t, "weight": w, "side": side} for t, w, side in DEMO_BOOK], book="__demo__", replace=True)
    x = await bk.xray(g, "__demo__")
    await s.execute(text("DELETE FROM book_positions WHERE book = '__demo__'"))
    await s.commit()
    return {"positions": [{"ticker": t, "weight": w, "side": side} for t, w, side in DEMO_BOOK],
            "drivers": [{k: d[k] for k in ("name", "ticker", "private", "long", "short", "net")} | {"through": [p["ticker"] for p in d["positions"]][:6]}
                        for d in x["drivers"][:8]],
            "countries": x["countries"][:8],
            "shared": [{"driver": sh["driver"], "kind": sh["kind"], "longs": [p["ticker"] for p in sh["longs"]],
                        "shorts": [p["ticker"] for p in sh["shorts"]]} for sh in x["shared"][:5]]}


async def thesis(s) -> dict:
    tid = (await s.execute(text("""SELECT t.id FROM theses t WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review')
        ORDER BY (t.p BETWEEN 0.15 AND 0.85) DESC, (SELECT count(*) FROM belief_updates b WHERE b.thesis_id = t.id) DESC LIMIT 1"""))).scalar()
    t = (await q(s, "SELECT id, title, question, stance, p, p_prior, horizon, created_at FROM theses WHERE id = :t", t=tid))[0]
    t["timeline"] = await q(s, """SELECT b.created_at::date AS day, b.thesis_p_after AS p, b.direction, left(c.text, 140) evidence
        FROM belief_updates b LEFT JOIN claims c ON c.id = b.claim_id WHERE b.thesis_id = :t ORDER BY b.created_at""", t=tid)
    t["pillars"] = await q(s, "SELECT text, p_prior, p FROM pillars WHERE thesis_id = :t ORDER BY idx", t=tid)
    t["kill_facts"] = await q(s, "SELECT description, metric, comparator, threshold, effect, status FROM falsifiers WHERE thesis_id = :t LIMIT 5", t=tid)
    return t


async def theses(s, n: int = 6) -> list[dict]:
    """Example theses for the site: the best-evidenced live ones, longs and shorts mixed, each with its probability path,
    two pillars and one kill fact."""
    rows = await q(s, """SELECT t.id, t.title, t.stance, t.p, t.p_prior, t.horizon, t.author,
        (SELECT count(*) FROM belief_updates b WHERE b.thesis_id = t.id) updates,
        (SELECT count(*) FROM thesis_claims tc WHERE tc.thesis_id = t.id) claims
        FROM theses t WHERE t.superseded_by IS NULL AND t.status IN ('active','needs_review') AND t.p IS NOT NULL
        ORDER BY updates DESC, claims DESC LIMIT 40""")
    by = lambda st: [r for r in rows if r["stance"] == st]
    pick = (by("long")[:3] + by("short")[:2] + by("neutral")[:1])[:n]
    for t in pick:
        t["question"] = await one(s, "SELECT question FROM theses WHERE id = :t", t=t["id"])
        t["timeline"] = await q(s, """SELECT b.created_at::date AS day, b.thesis_p_after AS p, b.direction, left(c.text, 220) evidence,
            src.name AS source FROM belief_updates b LEFT JOIN claims c ON c.id = b.claim_id LEFT JOIN sources src ON src.id = c.source_id
            WHERE b.thesis_id = :t ORDER BY b.created_at""", t=t["id"])
        t["path"] = [t["p_prior"]] + [r["p"] for r in t["timeline"]]
        t["pillars"] = await q(s, "SELECT text, p_prior, p FROM pillars WHERE thesis_id = :t ORDER BY idx", t=t["id"])
        t["kill_facts"] = await q(s, "SELECT description, status FROM falsifiers WHERE thesis_id = :t ORDER BY id LIMIT 8", t=t["id"])
        t["kill"] = t["kill_facts"][0]["description"] if t["kill_facts"] else None
        t["evidence"] = await q(s, """SELECT left(c.text, 200) text, c.as_of, src.name source FROM thesis_claims tc JOIN claims c ON c.id = tc.claim_id
            JOIN sources src ON src.id = c.source_id WHERE tc.thesis_id = :t ORDER BY c.score DESC NULLS LAST LIMIT 8""", t=t["id"])
    return pick


async def channel(s) -> dict:
    rows = await q(s, """SELECT c.ticker, e.name, c.quarter, c.base, c.implied, c.implied_growth, c.lo, c.hi, c.consensus, c.gap, c.z, c.drivers, c.backtest
        FROM channel_checks c JOIN entities e ON e.id = c.entity_id WHERE c.status = 'ok' AND c.ticker = 'VRT' ORDER BY c.as_of DESC LIMIT 1""")
    if not rows:
        rows = await q(s, """SELECT c.ticker, e.name, c.quarter, c.base, c.implied, c.implied_growth, c.lo, c.hi, c.consensus, c.gap, c.z, c.drivers, c.backtest
            FROM channel_checks c JOIN entities e ON e.id = c.entity_id WHERE c.status = 'ok' AND abs(c.z) >= 1.5 ORDER BY abs(c.z) DESC LIMIT 1""")
    c = rows[0]
    c["drivers"] = [{k: d.get(k) for k in ("label", "ticker", "relation", "lag", "pred_growth", "driver_growth", "mae", "naive_mae")}
                    for d in (c["drivers"] or []) if d.get("pred_growth") is not None][:6]
    bt = c.pop("backtest") or {}
    c["backtest"] = {k: bt.get(k) for k in ("n", "mae", "naive_mae", "beats_naive", "driver_err")}
    return c


async def earnings(s) -> dict:
    r = await q(s, """SELECT p.ticker, e.name, p.report_date, p.memo FROM earnings_preps p JOIN entities e ON e.id = p.entity_id
        WHERE p.memo IS NOT NULL AND p.stage = 'pre' AND p.ticker = 'VRT' ORDER BY p.updated_at DESC LIMIT 1""")
    if not r:
        r = await q(s, """SELECT p.ticker, e.name, p.report_date, p.memo FROM earnings_preps p JOIN entities e ON e.id = p.entity_id
            WHERE p.memo IS NOT NULL ORDER BY p.updated_at DESC LIMIT 1""")
    m = r[0]
    memo = m.pop("memo") or {}
    m["bar"] = memo.get("bar")
    m["listen_for"] = [{"item": x["item"], "why": x["why"]} for x in memo.get("listen_for", [])[:4]]
    m["beat_means"], m["miss_means"] = memo.get("beat_means"), memo.get("miss_means")
    return m


async def note(s) -> dict:
    r = await q(s, """SELECT n.headline, ea.name a, eb.name b, n.link_kind FROM notes n JOIN entities ea ON ea.id = n.src_id
        JOIN entities eb ON eb.id = n.dst_id WHERE n.kind = 'edge' AND n.basis = 'evidence' AND ea.ticker = 'MU' AND eb.ticker = 'NVDA' LIMIT 1""")
    return r[0] if r else {}


async def main() -> None:
    async with session() as s:
        snap = {"coverage": await coverage(s), "industries": await industries(s),
                "supply": {"PEP": await supply_web(s, "PEP"), "HSY": await supply_web(s, "HSY")},
                "transmission": await transmission(s), "thesis": await thesis(s), "theses": await theses(s), "channel": await channel(s),
                "earnings": await earnings(s), "note": await note(s)}
        snap["book"] = await book(s)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(snap, default=_j, indent=1, ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    asyncio.run(main())

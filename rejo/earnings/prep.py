"""Earnings prep sheet: what an analyst assembles by hand before a print, assembled by code.

Inputs (all code): consensus and its revisions, the surprise history, our bar (the chain-implied channel check),
what linked companies reported this season and the read-across into this name, and for every live thesis that
depends on the company: its pillars and kill facts, with the thesis probability under a beat or a miss computed with
the belief engine's own arithmetic (rejo/beliefs/update.py), not by a model.
Then one model call writes 'the bar' and 'what to listen for', citing only the numbered inputs [D1].. it was shown."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo import llm
from rejo.beliefs.update import clamp, log_lr, logit, sigmoid
from rejo.db import EarningsPrep, Entity, Falsifier, Pillar, Thesis, session

log = logging.getLogger("rejo.earnings")
PRINT_STRENGTH = ("strong", 85, "verified", 0.5)   # a reported quarter is a primary record


class ListenFor(BaseModel):
    item: str = Field(description="what to listen for or check in the print/call, concrete")
    why: str = Field(description="which thesis pillar, kill fact or gap it settles")
    refs: list[str] = Field(description="input ids it rests on, e.g. ['D3']")


class PrepMemo(BaseModel):
    bar: str = Field(description="2-3 sentences: the real bar for this print (consensus vs our chain-implied number vs what is priced), with numbers from the inputs")
    bar_refs: list[str]
    listen_for: list[ListenFor] = Field(description="3-6 items")
    beat_means: str = Field(description="one sentence: what a clear beat would mean for the theses")
    miss_means: str = Field(description="one sentence: what a clear miss would mean for the theses")


SYSTEM = """You prepare a buy-side analyst for a company's earnings print. Use ONLY the numbered inputs; cite them by id.
Be concrete and numeric. Say where our chain-implied estimate disagrees with consensus and what would settle it.
No generic advice ('watch guidance') unless tied to a specific pillar, kill fact or number in the inputs."""


def scenario(prior: float, pillars: list[dict], direction: int) -> float:
    """Thesis probability if the print moves every pillar that names the company by one strong primary-record step."""
    lr = log_lr(*PRINT_STRENGTH)
    deltas = []
    for p in pillars:
        cur = logit(p["p"]) + (direction * p["sign"] * lr if p["names_company"] else 0.0)
        deltas.append(cur - logit(p["p_prior"]))
    if not deltas:
        return clamp(prior)
    return clamp(sigmoid(logit(prior) + sum(deltas) / len(deltas) + 0.5 * min(deltas)))


async def assemble(eid: int, report_date: date | None = None) -> dict:
    async with session() as s:
        e = await s.get(Entity, eid)
        snap = (await s.execute(text("SELECT data, day FROM market_snapshots WHERE ticker = :t ORDER BY day DESC LIMIT 1"),
                                {"t": e.ticker})).first()
        data = (snap[0] if snap else {}) or {}
        report_date = report_date or (date.fromisoformat(data["next_earnings"]) if data.get("next_earnings") else None)
        cons = (data.get("consensus") or {}).get("0q") or {}
        cc = (await s.execute(text("""SELECT quarter, base, implied, implied_growth, lo, hi, consensus, gap, z, drivers, signals, backtest, as_of, status
            FROM channel_checks WHERE entity_id = :e ORDER BY as_of DESC LIMIT 1"""), {"e": eid})).mappings().first()
        peers = (await s.execute(text("""
            SELECT DISTINCT ON (o.id) o.id, o.ticker, o.name, l.kind, CASE WHEN l.src = :e THEN 'customer' ELSE 'supplier' END rel,
                   f.period_end, f.value, f.filed
            FROM entity_links l JOIN entities o ON o.id = CASE WHEN l.src = :e THEN l.dst ELSE l.src END
            JOIN fundamentals f ON f.ticker = o.ticker AND f.metric_key = 'revenue_growth' AND f.period = 'Q'
            WHERE (l.src = :e OR l.dst = :e) AND l.kind IN ('supplier_of','competitor_of','partner_of') AND l.origin <> 'proposed'
              AND f.filed > current_date - 50 ORDER BY o.id, f.period_end DESC"""), {"e": eid})).mappings().all()
        rips = (await s.execute(text("""
            SELECT r.sign, r.strength, r.explanation, c.id claim_id, c.text FROM ripples r JOIN claims c ON c.id = r.claim_id
            WHERE r.to_entity = :e AND r.created_at > now() - interval '30 days' ORDER BY r.strength DESC LIMIT 6"""), {"e": eid})).mappings().all()
        theses = []
        tids = {t for (t,) in (await s.execute(text("""
            SELECT DISTINCT p.thesis_id FROM pillars p JOIN theses t ON t.id = p.thesis_id
            WHERE :e = ANY(p.entity_ids) AND t.superseded_by IS NULL AND t.status IN ('active','needs_review')
            UNION SELECT DISTINCT f.thesis_id FROM falsifiers f JOIN theses t ON t.id = f.thesis_id
            WHERE :e = ANY(f.entity_ids) AND f.status = 'open' AND t.superseded_by IS NULL AND t.status IN ('active','needs_review')"""),
            {"e": eid})).all()}
        for tid in sorted(tids):
            t = await s.get(Thesis, tid)
            pls = (await s.scalars(select(Pillar).where(Pillar.thesis_id == tid).order_by(Pillar.idx))).all()
            sign = -1 if t.stance == "short" else 1
            pdata = [{"id": p.id, "text": p.text, "p": p.p, "p_prior": p.p_prior, "names_company": eid in (p.entity_ids or []),
                      "metric": p.metric_key, "sign": sign} for p in pls]
            kills = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == tid, Falsifier.status == "open"))).all()
            prior = t.p_prior if t.p_prior is not None else (t.p or 0.5)
            cur = t.p if t.p is not None else prior
            theses.append({
                "id": tid, "title": t.title, "stance": t.stance, "p": cur,
                "p_if_beat": scenario(prior, pdata, +1) if t.stance in ("long", "short") else None,
                "p_if_miss": scenario(prior, pdata, -1) if t.stance in ("long", "short") else None,
                "pillars": [p for p in pdata if p["names_company"]] or pdata[:3],
                "kill_facts": [{"id": f.id, "text": f.description, "metric": f.metric, "comparator": f.comparator,
                                "threshold": f.threshold, "effect": f.effect} for f in kills if eid in (f.entity_ids or []) or not f.entity_ids][:6]})
    return {
        "entity_id": eid, "ticker": e.ticker, "name": e.name, "report_date": str(report_date) if report_date else None,
        "consensus": {"revenue": cons.get("revenue_avg"), "revenue_low": cons.get("revenue_low"), "revenue_high": cons.get("revenue_high"),
                      "revenue_growth": cons.get("revenue_growth"), "eps": cons.get("eps_avg"), "eps_rev_30d": cons.get("eps_rev_30d"),
                      "eps_rev_90d": cons.get("eps_rev_90d"), "n": cons.get("n"), "as_of": str(snap[1]) if snap else None},
        "surprises": (data.get("surprises") or [])[-4:],
        "price": {"price": data.get("price"), "pe_forward": data.get("pe_forward"), "target_mean": data.get("target_mean"),
                  "short_float": data.get("short_float")},
        "channel": {k: (str(v) if k == "as_of" else v) for k, v in dict(cc).items()} if cc else None,
        "season": [{**dict(p), "period_end": str(p["period_end"]), "filed": str(p["filed"])} for p in peers],
        "read_across": [dict(r) for r in rips],
        "theses": theses,
    }


def inputs(d: dict) -> list[tuple[str, str]]:
    """Number every fact the memo may cite."""
    out: list[str] = []
    c = d["consensus"]
    if c.get("revenue"):
        out.append(f"Consensus revenue for the quarter {c['revenue']/1e9:.2f}B (range {(c.get('revenue_low') or 0)/1e9:.2f}-{(c.get('revenue_high') or 0)/1e9:.2f}B, "
                   f"{c.get('n') or '?'} analysts), implied YoY growth {((c.get('revenue_growth') or 0)*100):.1f}%.")
    if c.get("eps") is not None:
        out.append(f"Consensus EPS {c['eps']:.2f}; EPS estimate revisions: 30d {((c.get('eps_rev_30d') or 0)*100):+.1f}%, 90d {((c.get('eps_rev_90d') or 0)*100):+.1f}%.")
    for sp in d["surprises"]:
        if sp.get("surprise") is not None:
            out.append(f"Past EPS surprise {sp['quarter']}: actual {sp.get('eps_actual')} vs est {sp.get('eps_est')} ({sp['surprise']*100:+.1f}%).")
    ch = d.get("channel")
    if ch and ch.get("status") == "ok" and ch.get("implied"):
        bt = ch.get("backtest") or {}
        out.append(f"Our chain-implied revenue for {ch['quarter']}: {ch['implied']/1e9:.2f}B (range {ch['lo']/1e9:.2f}-{ch['hi']/1e9:.2f}B), "
                   f"gap vs consensus {((ch.get('gap') or 0)*100):+.1f}% (z {ch.get('z') or 0:+.2f}); backtest error {((bt.get('driver_err') or 0)*100):.0f}pp of growth, "
                   f"beat naive in {((bt.get('beats_naive') or 0)*100):.0f}% of {bt.get('n', 0)} past quarters.")
        for dr in (ch.get("drivers") or [])[:4]:
            if dr.get("pred_growth") is not None:
                out.append(f"Driver: {dr['label']} grew {dr['driver_growth']*100:+.1f}% YoY in {dr['driver_quarter']} (lag {dr['lag']}q, beta {dr['b']:.2f}).")
        for sg in (ch.get("signals") or [])[:4]:
            out.append(f"Chain signal [C{sg['claim_id']}] ({'+' if sg['direction'] > 0 else '-'}): {sg['text']}")
    elif ch:
        out.append("No chain-implied estimate: no supplier/customer/peer beat the naive forecast for this company.")
    for p in d["season"][:6]:
        out.append(f"{p['name']} ({p['rel'] if p['kind'] == 'supplier_of' else 'peer'}) reported this season: revenue growth {p['value']*100:+.1f}% YoY (quarter ended {p['period_end']}).")
    for r in d["read_across"][:4]:
        out.append(f"Read-across [C{r['claim_id']}] ({'+' if r['sign'] > 0 else '-'}{r['strength']:.1f}): {r['explanation'] or r['text']}")
    for t in d["theses"]:
        bm = f"; if beat -> p {t['p_if_beat']:.2f}, if miss -> p {t['p_if_miss']:.2f}" if t.get("p_if_beat") is not None else ""
        out.append(f"Thesis #{t['id']} ({t['stance']}, p {t['p']:.2f}{bm}): {t['title']}")
        for p in t["pillars"][:4]:
            out.append(f"  Pillar of #{t['id']} (p {p['p']:.2f}): {p['text']}")
        for k in t["kill_facts"][:3]:
            thr = f" [{k['metric']} {k['comparator']} {k['threshold']}]" if k.get("metric") else ""
            out.append(f"  Kill fact of #{t['id']} ({k['effect']}): {k['text']}{thr}")
    return [(f"D{i + 1}", x) for i, x in enumerate(out)]


async def build(eid: int, stage: str = "pre", report_date: date | None = None, enforce_budget: bool = True, write_memo: bool = True) -> dict:
    d = await assemble(eid, report_date)
    if not d["report_date"]:
        return {"error": "no upcoming report date"}
    ins = inputs(d)
    d["inputs"] = [{"id": i, "text": t} for i, t in ins]
    memo, usd = None, 0.0
    if write_memo and ins:
        try:
            out = await llm.structured(PrepMemo, system=SYSTEM, tier="reason", effort="low", max_tokens=2500, enforce_budget=enforce_budget,
                                       user=f"{d['name']} ({d['ticker']}) reports on {d['report_date']}.\n\nInputs:\n" + "\n".join(f"[{i}] {t}" for i, t in ins))
            ok = {i for i, _ in ins}
            memo = out.model_dump()
            memo["bar_refs"] = [r for r in out.bar_refs if r in ok]
            memo["listen_for"] = [x for x in memo["listen_for"] if set(x["refs"]) & ok]   # every item must rest on an input
            for x in memo["listen_for"]:
                x["refs"] = [r for r in x["refs"] if r in ok]
        except Exception as exc:
            log.info("prep memo %s: %s", d["ticker"], exc)
    async with session() as s:
        values = {"entity_id": eid, "ticker": d["ticker"], "report_date": date.fromisoformat(d["report_date"]), "stage": stage,
                  "data": d, "memo": memo, "usd": usd, "updated_at": datetime.now(timezone.utc)}
        stmt = insert(EarningsPrep).values(**values)
        await s.execute(stmt.on_conflict_do_update(constraint="uq_earnings_prep",
                                                   set_={k: stmt.excluded[k] for k in ("data", "memo", "usd", "updated_at")}))
        await s.commit()
    return {**d, "memo": memo, "stage": stage}


async def due(days_before: int = 3, enforce_budget: bool = True, limit: int = 20) -> dict:
    """Prep sheets for covered companies reporting within `days_before` days (pre), refreshed on the day (day)."""
    from rejo.earnings.calendar import upcoming

    stats = {"pre": 0, "day": 0}
    for r in (await upcoming(days=days_before, back=0, only_covered=True))[:limit]:
        stage = "day" if r["report_date"] == date.today() else "pre"
        if r["prep_stage"] in (stage, "day", "post"):
            continue
        await build(r["entity_id"], stage, r["report_date"], enforce_budget=enforce_budget)
        stats[stage] += 1
    return stats

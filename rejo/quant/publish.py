"""Readings -> stored fundamentals + verified claims.

Each quarter of each ticker becomes one item (a generated fact sheet) and one claim per headline metric whose quote is
its line in that sheet, so the source viewer, citations, kill-fact matching and belief updates all work unchanged.
Only a quarter filed in the last two weeks is scored like news; anything older lands as monitor-grade context."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timezone

from sqlalchemy import select

from rejo.db import Claim, Entity, Fundamental, Item, MarketSnapshot, Source, session
from rejo.quant.derive import RATIO, fmt, money, sentence

SEC_SOURCE, MKT_SOURCE = "rejo:sec-xbrl", "rejo:market-data"
HEADLINE = ["revenue", "revenue_growth", "revenue_growth_qoq", "gross_margin", "operating_margin", "net_income",
            "eps_diluted", "capex", "capex_intensity", "rnd", "operating_cash_flow", "fcf", "inventory",
            "deferred_revenue", "purchase_obligations"]
CLAIM_QUARTERS = 1        # claims for the newest quarter only; history lives in `fundamentals`
NEWS_DAYS = 14            # a quarter filed within this many days is news (scored); older is monitor-grade context


async def ensure_sources(s) -> None:
    if not await s.get(Source, SEC_SOURCE):
        s.add(Source(id=SEC_SOURCE, name="SEC XBRL financials (rejo)", channel="Filings & IR", kind="derived", tier="A",
                     resolve_status="resolved", access_method="derived", layers=[]))
    if not await s.get(Source, MKT_SOURCE):
        s.add(Source(id=MKT_SOURCE, name="Market data: consensus, valuation, targets (rejo)", channel="Markets",
                     kind="derived", tier="B", resolve_status="resolved", access_method="derived", layers=[]))
    await s.flush()


def _at(d: str | date) -> datetime:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return datetime.combine(d, time(21), tzinfo=timezone.utc)


async def store_quarters(ticker: str, series: dict[str, dict], derived: dict[str, dict[str, float]], source: str,
                         cik: int | None = None) -> list[int]:
    """Upsert fundamentals; publish claims for the latest quarters. Returns new claim ids."""
    new: list[int] = []
    async with session() as s:
        await ensure_sources(s)
        ent = await s.scalar(select(Entity).where(Entity.ticker == ticker))
        name = ent.name if ent else ticker
        rows: dict[tuple[str, str], dict] = {}
        for m, v in series.items():
            for end, q in v["quarters"].items():
                rows[(m, end)] = {"value": q["value"], "unit": v["unit"], "filed": q.get("filed"), "accn": q.get("accn"),
                                  "fiscal": q.get("fiscal"), "period": "I" if m in ("inventory", "cash", "deferred_revenue", "purchase_obligations") else "Q"}
        for m, v in derived.items():
            base = series.get("revenue", {}).get("quarters", {})
            for end, val in v.items():
                b = base.get(end, {})
                rows[(m, end)] = {"value": val, "unit": "ratio" if m in RATIO else series.get("revenue", {}).get("unit", "USD"),
                                  "filed": b.get("filed"), "accn": b.get("accn"), "fiscal": b.get("fiscal"), "period": "Q"}
        existing = {(f.metric_key, f.period_end.isoformat()): f for f in (await s.scalars(
            select(Fundamental).where(Fundamental.ticker == ticker))).all()}
        changed_ends: set[str] = set()
        for (m, end), r in rows.items():
            f = existing.get((m, end))
            filed = date.fromisoformat(r["filed"]) if r.get("filed") else None
            if f is None:
                s.add(Fundamental(entity_id=ent.id if ent else None, ticker=ticker, metric_key=m, period_end=date.fromisoformat(end),
                                  period=r["period"], fiscal=r["fiscal"], value=r["value"], unit=r["unit"], source=source,
                                  filed=filed, accn=r["accn"]))
                changed_ends.add(end)
            elif abs(f.value - r["value"]) > 1e-9 * max(1.0, abs(r["value"])):
                f.value, f.filed, f.accn = r["value"], filed, r["accn"]
                f.claim_id = None
                changed_ends.add(end)
        await s.flush()

        # Claims for the latest quarters (by revenue period ends), one fact-sheet item per quarter.
        ends = sorted({e for (m, e) in rows if m == "revenue"})[-CLAIM_QUARTERS:]
        funds = {(f.metric_key, f.period_end.isoformat()): f for f in (await s.scalars(
            select(Fundamental).where(Fundamental.ticker == ticker))).all()}
        for i, end in enumerate(ends):
            if end not in changed_ends and all((funds.get((m, end)) is None or funds[(m, end)].claim_id) for m in HEADLINE):
                continue
            rev = funds.get(("revenue", end))
            fiscal = rev.fiscal if rev else None
            lines = []
            for m in HEADLINE:
                f = funds.get((m, end))
                if f is not None:
                    lines.append((m, f, sentence(name, m, f.value, f.unit, end, fiscal)))
            if not lines:
                continue
            filed = rev.filed if rev and rev.filed else date.fromisoformat(end)
            src_label = "SEC XBRL" if source == "sec-xbrl" else "reported statements (market data)"
            body = (f"{name} ({ticker}) reported financials for the quarter ended {end}"
                    + (f" ({fiscal})" if fiscal and "None" not in fiscal else "") + f", from {src_label}"
                    + (f", filed {filed}" if filed else "") + ". Derived ratios are computed by rejo from the reported values.\n\n"
                    + "\n".join(t for _, _, t in lines))
            h = hashlib.sha256(f"{source}|{ticker}|{end}".encode()).hexdigest()
            item = await s.scalar(select(Item).where(Item.content_hash == h))
            url = (f"https://www.sec.gov/Archives/edgar/data/{cik}/{rev.accn.replace('-', '')}/" if (cik and rev and rev.accn)
                   else f"https://finance.yahoo.com/quote/{ticker}/financials")
            src_id = SEC_SOURCE if source == "sec-xbrl" else MKT_SOURCE
            if item is None:
                item = Item(content_hash=h, source_id=src_id, title=f"{name} ({ticker}) {fiscal or end}: reported financials",
                            body=body, url=url, published_at=_at(filed), kind="filing", extract_status="skipped",
                            meta={"ticker": ticker, "period_end": end, "quant": True})
                s.add(item)
            else:
                item.body = body
            await s.flush()
            latest = i == len(ends) - 1 and filed is not None and (date.today() - filed).days <= NEWS_DAYS
            for m, f, text in lines:
                if f.claim_id and end not in changed_ends:
                    continue
                c = Claim(item_id=item.id, source_id=src_id, text=text, quote=text, quote_start=body.index(text),
                          entities=[name], entity_ids=[ent.id] if ent else [], metric=m, metric_key=m, value=f.value,
                          unit=f.unit, as_of=filed, valid_from=date.fromisoformat(end), evidence_class="factual", layers=[],
                          industries=[ent.industry] if ent and ent.industry else [], stage=ent.stage if ent else None,
                          sectors=[ent.sector] if ent and ent.sector else [],
                          status="verified" if source == "sec-xbrl" else "single_source",
                          status_note=("Primary record: SEC XBRL company facts" if source == "sec-xbrl" else "Reported statements via market data"),
                          direction=("up" if f.value > 0 else "down") if "growth" in m else None,
                          # Older quarters are history, not news: they enter as monitor-grade context.
                          score=None if latest else 50.0, decision=None if latest else "monitor")
                s.add(c)
                await s.flush()
                f.claim_id = c.id
                new.append(c.id)
        await s.commit()
    return new


SNAP_RULES = {  # metric -> material change (relative for levels, absolute points for ratios) that earns a new claim
    "consensus_revenue_q": 0.015, "consensus_revenue_growth": 0.03, "eps_revision_30d": 0.02, "target_upside": 0.05,
    "pe_forward": 0.08,
}


def snapshot_lines(name: str, snap: dict) -> list[tuple[str, float, str, str]]:
    """(metric, value, unit, sentence) for what the market currently expects."""
    out = []
    cur = snap.get("fin_currency") or "USD"
    q = (snap.get("consensus") or {}).get("0q") or {}
    if q.get("revenue_avg"):
        rng = f" (range {money(q['revenue_low'], cur)}–{money(q['revenue_high'], cur)}" if q.get("revenue_low") else " ("
        out.append(("consensus_revenue_q", q["revenue_avg"], cur,
                    f"Consensus expects {name} revenue of {money(q['revenue_avg'], cur)} for the current quarter{rng}, "
                    f"{int(q.get('n') or 0)} analysts)."))
    if q.get("revenue_growth") is not None:
        out.append(("consensus_revenue_growth", q["revenue_growth"], "ratio",
                    f"Consensus expects {name} current-quarter revenue growth of {q['revenue_growth'] * 100:+.1f}% year over year."))
    y = (snap.get("consensus") or {}).get("0y") or {}
    if y.get("eps_rev_30d") is not None:
        out.append(("eps_revision_30d", y["eps_rev_30d"], "ratio",
                    f"Analysts revised {name} current-year EPS estimates {y['eps_rev_30d'] * 100:+.1f}% over the last 30 days "
                    f"({(y.get('eps_rev_90d') or 0) * 100:+.1f}% over 90 days)."))
    if snap.get("target_upside") is not None and snap.get("price"):
        out.append(("target_upside", snap["target_upside"], "ratio",
                    f"The mean analyst price target for {name} is {snap['target_mean']:.2f}, {snap['target_upside'] * 100:+.1f}% "
                    f"versus the {snap['price']:.2f} share price ({int(snap.get('n_analysts') or 0)} analysts)."))
    if snap.get("pe_forward"):
        ev = f" and {snap['ev_sales']:.1f}x EV/sales" if snap.get("ev_sales") else ""
        out.append(("pe_forward", snap["pe_forward"], "x", f"{name} trades at {snap['pe_forward']:.1f}x forward earnings{ev}."))
    for su in (snap.get("surprises") or [])[-1:]:
        if su.get("surprise") is not None:
            word = "beat" if su["surprise"] >= 0 else "missed"
            out.append(("eps_surprise", su["surprise"], "ratio",
                        f"{name} {word} consensus EPS by {abs(su['surprise']) * 100:.1f}% for the quarter ended {su['quarter']} "
                        f"(actual {su['eps_actual']} vs {su['eps_est']:.2f} expected)."))
    return out


async def store_snapshot(ticker: str, snap: dict) -> list[int]:
    """Save today's snapshot; publish claims for the first reading and for material changes only."""
    new: list[int] = []
    day = date.fromisoformat(snap["day"])
    async with session() as s:
        await ensure_sources(s)
        ent = await s.scalar(select(Entity).where(Entity.ticker == ticker))
        name = ent.name if ent else ticker
        row = await s.scalar(select(MarketSnapshot).where(MarketSnapshot.ticker == ticker, MarketSnapshot.day == day))
        if row is None:
            s.add(MarketSnapshot(ticker=ticker, day=day, data=snap))
        else:
            row.data = snap
        lines = snapshot_lines(name, snap)
        if not lines:
            await s.commit()
            return new
        last = {}
        for c in (await s.scalars(select(Claim).where(Claim.source_id == MKT_SOURCE, Claim.entity_ids.contains([ent.id] if ent else []),
                                                       Claim.metric.in_([m for m, *_ in lines])).order_by(Claim.id))).all():
            last[c.metric] = c
        keep = []
        for m, v, unit, text in lines:
            prev = last.get(m)
            if m == "eps_surprise":
                if prev is not None and prev.text == text:
                    continue
            elif prev is not None:
                thr = SNAP_RULES.get(m, 0.05)
                moved = abs(v - (prev.value or 0)) if m in ("eps_revision_30d", "target_upside", "consensus_revenue_growth") else \
                    (abs(v / prev.value - 1) if prev.value else 1)
                if moved < thr:
                    continue
            keep.append((m, v, unit, text, prev is None))
        if keep:
            body = f"Market data for {name} ({ticker}) on {day}: consensus estimates, revisions, valuation and analyst targets.\n\n" \
                   + "\n".join(t for _, _, _, t, _ in keep)
            h = hashlib.sha256(f"{MKT_SOURCE}|{ticker}|{day}|{body}".encode()).hexdigest()
            item = Item(content_hash=h, source_id=MKT_SOURCE, title=f"{name} ({ticker}) market expectations {day}", body=body,
                        url=f"https://finance.yahoo.com/quote/{ticker}/analysis", published_at=datetime.now(timezone.utc),
                        kind="dataset", extract_status="skipped", meta={"ticker": ticker, "quant": True})
            s.add(item)
            await s.flush()
            for m, v, unit, text, baseline in keep:
                c = Claim(item_id=item.id, source_id=MKT_SOURCE, text=text, quote=text, quote_start=body.index(text),
                          entities=[name], entity_ids=[ent.id] if ent else [], metric=m, metric_key=m, value=v, unit=unit,
                          as_of=day, valid_from=day, evidence_class="signal", layers=[], status="single_source",
                          industries=[ent.industry] if ent and ent.industry else [], stage=ent.stage if ent else None,
                          sectors=[ent.sector] if ent and ent.sector else [],
                          status_note="Market data (consensus/valuation), not a primary record",
                          direction=("up" if v > 0 else "down") if m in ("eps_revision_30d", "eps_surprise") else None,
                          score=50.0 if baseline else None, decision="monitor" if baseline else None)
                s.add(c)
                await s.flush()
                new.append(c.id)
        await s.commit()
    return new

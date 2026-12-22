"""Signals -> company_signals rows and cited claims (the pattern of rejo/chain/publish.py).

Claims are preset to `monitor`, score 50, with no direction: an insider trade is context until a study says which kinds
predict anything (rejo/signals/study.py). Scored like other filings they would all be `act` and read as price shocks.
No model ever sees them on arrival: kill facts match by metric only, and beliefs and notes skip this source. rejo's
realtime processor picks them up for kill facts and alerts on its next pass."""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy.dialects.postgresql import insert

from rejo import events
from rejo.db import Claim, CompanySignal, Entity, Item, Source, session
from rejo.signals import SOURCE
from rejo.signals.rules import Signal

log = logging.getLogger("rejo.signals")
FRESH_DAYS = 14          # older signals (backfill) are kept for the study, without claims or notifications
METRIC = {"cluster_buy": ("insider_buy", "USD"), "exec_buy": ("insider_buy", "USD"), "unusual_sale": ("insider_sale", "USD"),
          "planned_sale": ("insider_planned_sale", "USD"), "new_13d": ("stake_pct", "%"), "stake_taken": ("stake_pct", "%")}


async def ensure_source(s) -> None:
    if not await s.get(Source, SOURCE):
        s.add(Source(id=SOURCE, name="Insider and ownership filings (SEC, rejo)", channel="Filings & IR", kind="derived", tier="A",
                     resolve_status="resolved", access_method="derived", layers=[]))
        await s.flush()


async def store(signals: list[Signal], fresh_days: int = FRESH_DAYS) -> list[int]:
    """Insert what is new; returns the new signal ids. Rerunning with the same signals stores and publishes nothing."""
    if not signals:
        return []
    cutoff = datetime.now(UTC).date() - timedelta(days=fresh_days)
    new, claims, ents = [], [], set()
    async with session() as s:
        await ensure_source(s)
        for g in sorted(signals, key=lambda x: x.day):
            sid = await s.scalar(insert(CompanySignal).values(
                dedupe_key=g.dedupe_key, entity_id=g.entity_id, officer_id=g.officer_id, kind=g.kind, day=g.day, title=g.title,
                detail=g.detail, value=g.value, severity=g.severity, url=g.url, item_id=g.meta.get("item_id"),
                meta={k: v for k, v in g.meta.items() if k != "item_id"} | {"accession": g.accession},
            ).on_conflict_do_nothing(index_elements=[CompanySignal.dedupe_key]).returning(CompanySignal.id))
            if sid is None:
                continue
            new.append(sid)
            if g.day < cutoff:
                continue
            ents.add(g.entity_id)
            if g.kind in METRIC:      # 8-K items are already in the evidence as their own filing
                row = await s.get(CompanySignal, sid)
                row.item_id, row.claim_id = await _claim(s, g)
                claims.append(row.claim_id)
        await s.commit()
    if ents:
        await events.publish("signal.new", n=len(new), entity_ids=sorted(ents)[:300])
    if claims:
        await events.publish("claim.new", claim_ids=claims[:500], act=0, entity_ids=sorted(ents)[:300])
    return new


async def _claim(s, g: Signal) -> tuple[int, int]:
    ent = await s.get(Entity, g.entity_id)
    metric, unit = METRIC[g.kind]
    body = f"{ent.name}: SEC filing {g.accession}, filed {g.day}.\n\n{g.title}" + (f"\n\n{g.detail}" if g.detail else "")
    h = hashlib.sha256(f"{SOURCE}|{g.dedupe_key}".encode()).hexdigest()
    item = Item(content_hash=h, source_id=SOURCE, external_id=g.accession, title=g.title[:300], body=body, url=g.url,
                published_at=datetime.combine(g.day, time(21), tzinfo=UTC), kind="filing", extract_status="skipped",
                meta={"ticker": ent.ticker, "accession": g.accession, "signal": g.kind, "quant": True})
    s.add(item)
    await s.flush()
    c = Claim(item_id=item.id, source_id=SOURCE, text=g.title, quote=g.title, quote_start=body.index(g.title), entities=[ent.name],
              entity_ids=[ent.id], metric=metric, metric_key=metric, value=g.value, unit=unit if g.value is not None else None,
              as_of=g.day, valid_from=g.day, evidence_class="factual", layers=[], industries=[ent.industry] if ent.industry else [],
              stage=ent.stage, sectors=[ent.sector] if ent.sector else [], status="verified",
              status_note=f"Computed from SEC filing {g.accession}", direction=None, score=50.0, decision="monitor")
    s.add(c)
    await s.flush()
    return item.id, c.id

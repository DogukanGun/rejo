"""Shared serializers and small helpers for the API routers."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

from rejo.db import Claim, Item, Source


def today() -> date:
    return datetime.now(timezone.utc).date()


def claim_row(c: Claim, src: Source, it: Item | None = None) -> dict:
    d = {"id": c.id, "text": c.text, "quote": c.quote, "as_of": c.as_of, "evidence_class": c.evidence_class,
         "entities": c.entities, "entity_ids": c.entity_ids, "metric": c.metric, "metric_key": c.metric_key,
         "value": c.value, "unit": c.unit, "direction": c.direction, "layers": c.layers, "score": c.score,
         "sectors": c.sectors or [], "themes": c.themes or [],
         "decision": c.decision, "corroboration": len((c.score_parts or {}).get("corroborating_sources") or []),
         "status": c.status, "status_note": c.status_note, "verified_value": c.verified_value, "relevance": c.relevance,
         "verdict": c.verdict, "gate": c.gate, "claim_type": c.claim_type, "speaker": c.speaker, "start_s": c.start_s,
         "source": {"id": src.id, "name": src.name, "channel": src.channel, "tier": src.tier}}
    if it is not None:
        d["item"] = {"id": it.id, "title": it.title, "url": it.url, "published_at": it.published_at, "kind": it.kind}
    return d


def series(rows: dict[date, int], days: int, end: date | None = None) -> list[int]:
    end = end or today()
    return [int(rows.get(end - timedelta(days=days - 1 - i), 0)) for i in range(days)]


class TTLCache:
    def __init__(self, ttl: float) -> None:
        self.ttl, self.data = ttl, {}

    def get(self, key):
        v = self.data.get(key)
        return v[1] if v and time.monotonic() - v[0] < self.ttl else None

    def put(self, key, value):
        self.data[key] = (time.monotonic(), value)
        return value

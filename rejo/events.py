"""The event bus: Postgres LISTEN/NOTIFY on one channel.

Every producer publishes; anything can subscribe (the realtime processor, the SSE endpoint
the web app listens on). Events are small JSON envelopes; the data itself stays in tables.

  item.new      {"source_id", "item_ids": [...], "channel"}       new raw items stored
  claim.new     {"claim_ids": [...], "act": n}                    claims extracted + scored
  thesis.event  {"thesis_id", "event_id", "effect", "claim_id", "match"}   a falsifier fired
  source.health {"source_id", "status"}                           a stream connected/dropped
  signal.new    {"n", "entity_ids"}                               company signals found (insiders, stakes, executives)
  alert.hit     {"search_id", "search_name", "n", "claim_ids"}    a saved-search alert matched new claims
  belief.update {"thesis_id", "pillar_id", "claim_id", "p_before", "p_after", "pillar"}   evidence moved a belief
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

import asyncpg

from rejo.config import settings

log = logging.getLogger(__name__)
CHANNEL = "rejo_events"
MAX_PAYLOAD = 7000  # NOTIFY payload limit is 8000 bytes


def _dsn() -> str:
    return settings().database_url.replace("postgresql+asyncpg://", "postgresql://")


_pub: asyncpg.Connection | None = None
_pub_lock = asyncio.Lock()


async def publish(kind: str, **data: Any) -> None:
    global _pub
    env = {"kind": kind, "at": datetime.now(timezone.utc).isoformat(), **data}
    raw = json.dumps(env, default=str)
    if len(raw) > MAX_PAYLOAD:  # keep the envelope, drop oversized lists
        env = {k: (v[:200] if isinstance(v, list) else v) for k, v in env.items()} | {"truncated": True}
        raw = json.dumps(env, default=str)[:MAX_PAYLOAD]
    try:
        async with _pub_lock:
            if _pub is None or _pub.is_closed():
                _pub = await asyncpg.connect(_dsn())
            await _pub.execute("SELECT pg_notify($1, $2)", CHANNEL, raw)
    except (OSError, asyncpg.PostgresError) as exc:  # events are best effort; data is already committed
        log.warning("publish %s failed: %s", kind, exc)
        _pub = None


async def subscribe() -> AsyncIterator[dict]:
    """Yield events forever; reconnects on connection loss."""
    while True:
        queue: asyncio.Queue[str] = asyncio.Queue()
        try:
            conn = await asyncpg.connect(_dsn())
            await conn.add_listener(CHANNEL, lambda *_args: queue.put_nowait(_args[-1]))
            while not conn.is_closed():
                try:
                    raw = await asyncio.wait_for(queue.get(), timeout=30)
                except TimeoutError:
                    continue
                yield json.loads(raw)
        except (OSError, asyncpg.PostgresError) as exc:
            log.warning("event subscription lost (%s); reconnecting", exc)
            await asyncio.sleep(2)

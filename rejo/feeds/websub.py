"""WebSub (PubSubHubbub): feeds that name a hub push new entries to us the moment they publish, for free.

The RSS fetcher records a feed's hub in sources.feed_state["websub"]. This module subscribes (and renews before the
lease runs out); rejo/api/routers/hooks.py answers the hub's verification and takes the pushes. Each subscription has
its own secret (HMAC of WEBSUB_SECRET and the source id), so a push is accepted only if the hub signed it with it.
Once a subscription is verified the source is polled only every 6 h as a safety net (feeds/cadence.py)."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import timedelta

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import Source, session
from rejo.fetchers.base import parse_date, utcnow

log = logging.getLogger(__name__)

LEASE = 10 * 86400
RETRY = timedelta(hours=6)


def enabled() -> bool:
    s = settings()
    return bool(s.feeds_websub and s.websub_secret and s.public_hook_url)


def secret_for(source_id: str) -> str:
    return hmac.new(settings().websub_secret.encode(), f"websub:{source_id}".encode(), hashlib.sha256).hexdigest()


def callback(source_id: str) -> str:
    return f"{settings().public_hook_url.rstrip('/')}/websub/{source_id}"


def signature_ok(source_id: str, body: bytes, header: str | None) -> bool:
    """X-Hub-Signature: sha1=… / sha256=… / sha512=… over the raw body."""
    if not header or "=" not in header:
        return False
    algo, sig = header.split("=", 1)
    if algo not in ("sha1", "sha256", "sha384", "sha512"):
        return False
    want = hmac.new(secret_for(source_id).encode(), body, getattr(hashlib, algo)).hexdigest()
    return hmac.compare_digest(want, sig.strip())


async def subscribe(client: httpx.AsyncClient, src: Source, mode: str = "subscribe") -> str:
    ws = (src.feed_state or {}).get("websub") or {}
    r = await client.post(ws["hub"], data={
        "hub.mode": mode, "hub.topic": ws["topic"], "hub.callback": callback(src.id),
        "hub.secret": secret_for(src.id), "hub.lease_seconds": str(LEASE)})
    return f"{r.status_code}"


async def renew_due() -> dict:
    """Subscribe sources whose feed names a hub and that are not (or soon no longer) verified."""
    if not enabled():
        return {"skipped": "set WEBSUB_SECRET and PUBLIC_HOOK_URL"}
    from rejo.fetchers.base import http_client

    now = utcnow()
    stats = {"asked": 0, "accepted": 0}
    async with session() as s:
        rows = (await s.scalars(select(Source).where(Source.enabled.is_(True), Source.feed_state["websub"].is_not(None)))).all()
    async with http_client() as client:
        for src in rows:
            ws = dict((src.feed_state or {}).get("websub") or {})
            if not ws.get("hub"):
                continue
            exp, tried = parse_date(ws.get("expires")), parse_date(ws.get("asked"))
            fresh = ws.get("active") and exp and exp - now > timedelta(days=1)
            if fresh or (tried and now - tried < RETRY):
                continue
            try:
                code = await subscribe(client, src)
            except httpx.HTTPError as exc:
                code = type(exc).__name__
            stats["asked"] += 1
            stats["accepted"] += code in ("202", "204")
            ws.update(asked=now.isoformat(), answer=code)
            async with session() as s:
                row = await s.get(Source, src.id)
                row.feed_state = {**(row.feed_state or {}), "websub": {**((row.feed_state or {}).get("websub") or {}), **ws}}
                await s.commit()
    log.info("websub: %s", stats)
    return stats

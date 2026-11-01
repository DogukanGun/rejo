"""Public endpoints that outside services call: WebSub hubs verify subscriptions and push new feed entries here.
Caddy exposes only /hooks/websub/* on the app domain; nothing here reads or returns rejo data."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from rejo.db import Source, session
from rejo.feeds import websub
from rejo.fetchers.base import RawItem, html_to_text, utcnow

router = APIRouter(prefix="/hooks")


@router.get("/websub/{source_id}")
async def verify(source_id: str, request: Request):
    q = request.query_params
    mode, topic, challenge = q.get("hub.mode"), q.get("hub.topic"), q.get("hub.challenge")
    if not websub.enabled() or not challenge:
        raise HTTPException(404)
    async with session() as s:
        src = await s.get(Source, source_id)
        ws = dict(((src.feed_state or {}).get("websub") or {}) if src else {})
        if not src or ws.get("topic") != topic:
            raise HTTPException(404)
        if mode == "subscribe":
            lease = int(q.get("hub.lease_seconds") or websub.LEASE)
            ws.update(active=True, expires=(utcnow() + timedelta(seconds=lease)).isoformat())
        elif mode == "unsubscribe":
            ws.update(active=False)
        else:   # "denied"
            ws.update(active=False, denied=q.get("hub.reason") or "denied")
        src.feed_state = {**(src.feed_state or {}), "websub": ws}
        await s.commit()
    return PlainTextResponse(challenge)


@router.post("/websub/{source_id}")
async def push(source_id: str, request: Request):
    from rejo.fetchers.rss import parse_feed
    from rejo.store.ingest import store_items

    body = await request.body()
    if not websub.enabled() or len(body) > 5_000_000:
        raise HTTPException(404)
    if not websub.signature_ok(source_id, body, request.headers.get("x-hub-signature")):
        return Response(status_code=202)   # the spec: acknowledge, but ignore unsigned or mis-signed content
    async with session() as s:
        src = await s.get(Source, source_id)
    if not src or not src.enabled:
        return Response(status_code=202)
    params = next((t.get("params") or {} for t in (src.params or {}).get("targets") or [] if t.get("method") == "rss"), {})
    items = [RawItem(external_id=e["id"], title=e["title"], url=e["url"], published_at=e["date"] or utcnow(),
                     body=html_to_text(e["body"]), author=e.get("author"), kind=params.get("kind", "article"),
                     meta={"feed": src.endpoint, "via": "websub"})
             for e in parse_feed(body.decode("utf-8", "replace"), src.endpoint or "")]
    await store_items(source_id, items)   # dedupes by hash and publishes item.new
    return Response(status_code=202)

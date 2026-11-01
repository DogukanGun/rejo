"""Bluesky: the free social stream while the paid X stream is off.

    python -m rejo.stream.bluesky match            # suggest Bluesky accounts for our X sources -> data/bluesky-matches.csv
    python -m rejo.stream.bluesky add data/bluesky-matches.csv   # create sources for rows marked approve=yes
    python -m rejo.stream.bluesky add-handle someone.bsky.social --tier B

Posts arrive through Jetstream (Bluesky's public JSON firehose, no account or key), filtered server-side to the
accounts we follow. A Bluesky source also carries a `bluesky` poll target (public AppView author feed), which the
poller runs every 6 h as a safety net and to backfill after an outage.

Matching never guesses: an X account's Bluesky twin is only suggested when the profile itself points at it (the bio
names the X handle or links x.com/twitter.com/<handle>), or the Bluesky handle is the same name with the same display
name. Nothing becomes a source until a person marks the row approve=yes."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import re
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import Source, session
from rejo.fetchers.base import clean_text, get, http_client, utcnow

log = logging.getLogger(__name__)

from rejo.fetchers.bluesky import APPVIEW, CHANNEL, JETSTREAM, BlueskyFetcher, post_url, to_item  # noqa: F401


# --------------------------------------------------------------------------- stream
async def followed() -> dict[str, tuple[str, str]]:
    """DID -> (source id, handle) for every enabled Bluesky source."""
    async with session() as s:
        rows = (await s.scalars(select(Source).where(Source.channel == CHANNEL, Source.enabled.is_(True)))).all()
    return {x.extra["did"]: (x.id, x.extra.get("handle") or x.extra["did"]) for x in rows if (x.extra or {}).get("did")}


async def listen(stop: asyncio.Event | None = None) -> None:
    """Jetstream, filtered to our accounts. Resumes from the last event time after a drop, so nothing is missed;
    the per-account daily cap keeps one chatty account from flooding extraction."""
    import websockets

    from rejo import events
    from rejo.feeds import heartbeat
    from rejo.store.ingest import store_items

    stop = stop or asyncio.Event()
    cursor = int((utcnow() - timedelta(minutes=10)).timestamp() * 1_000_000)
    per_day: dict[tuple[str, str], int] = defaultdict(int)
    cap = settings().bluesky_daily_cap
    attempt = 0
    while not stop.is_set():
        by_did = await followed()
        if not by_did:
            log.info("bluesky: no accounts yet (python -m rejo.stream.bluesky match); checking again in 30 min")
            await asyncio.sleep(1800)
            continue
        url = f"{JETSTREAM[attempt % 2]}?requireHello=true&cursor={cursor}"
        try:
            async with websockets.connect(url, ping_interval=30, ping_timeout=30, max_size=2**21) as ws:
                await ws.send(json.dumps({"type": "options_update", "payload": {
                    "wantedCollections": ["app.bsky.feed.post"], "wantedDids": list(by_did)}}))
                log.info("bluesky stream connected; following %s accounts", len(by_did))
                await events.publish("source.health", source_id="bluesky-stream", status="connected")
                await heartbeat.beat("bluesky", "connected", following=len(by_did))
                attempt = 0
                refresh, next_beat, n = utcnow() + timedelta(minutes=30), utcnow() + timedelta(minutes=1), 0
                while True:
                    try:   # wake at least once a minute so the heartbeat stays fresh when followed accounts are quiet
                        raw = await asyncio.wait_for(ws.recv(), timeout=60)
                    except TimeoutError:
                        raw = None
                    if utcnow() > next_beat:
                        await heartbeat.beat("bluesky", "connected", following=len(by_did), stored=n)
                        next_beat = utcnow() + timedelta(minutes=1)
                    if utcnow() > refresh or stop.is_set():   # pick up newly added accounts
                        break
                    if raw is None:
                        continue
                    msg = json.loads(raw)
                    cursor = max(cursor, int(msg.get("time_us") or 0))
                    c = msg.get("commit") or {}
                    if msg.get("kind") == "commit" and c.get("operation") == "create" and msg.get("did") in by_did:
                        k = (msg["did"], utcnow().date().isoformat())
                        sid, handle = by_did[msg["did"]]
                        if per_day[k] < cap and (it := to_item(msg["did"], handle, c["rkey"], c.get("record") or {})):
                            per_day[k] += 1
                            n += await store_items(sid, [it])
        except Exception as exc:
            attempt += 1
            log.warning("bluesky stream dropped (%s); reconnecting", type(exc).__name__)
            await events.publish("source.health", source_id="bluesky-stream", status="disconnected")
            await heartbeat.beat("bluesky", "disconnected", error=type(exc).__name__)
            await asyncio.sleep(min(300, 5 * 2 ** min(attempt, 6)))
        cursor -= 5_000_000   # small overlap on resume; items dedupe by hash


# --------------------------------------------------------------------------- matching
_NOT_THEM = re.compile(r"mirror|relay|unofficial|not affiliated|parody|fan account|bot\b|former|prev\b|previously|ex[- ]", re.I)


def _name_tokens(n: str) -> set[str]:
    return {t for t in re.sub(r"\(@?[^)]*\)", "", clean_text(n).lower()).replace("-", " ").split() if len(t) > 1}


def _evidence(x_handle: str, x_name: str, a: dict) -> str | None:
    """Only the account itself: it links its own X profile (or uses the same handle) and carries the same name.
    Employees who mention their employer, mirror bots and parody accounts are refused."""
    h = x_handle.lower().lstrip("@")
    bio = a.get("description") or ""
    if _NOT_THEM.search(bio) or a["handle"] == "handle.invalid" or a["handle"].endswith((".xmirror.bot", ".selfhosted.social")):
        return None
    same_name = bool(_name_tokens(x_name)) and _name_tokens(x_name) <= _name_tokens(a.get("displayName") or "")
    if not same_name:
        return None
    if re.search(rf"(x\.com|twitter\.com)/{re.escape(h)}(\b|/|$)", bio.lower()):
        return "profile links its own X account, same name"
    if a["handle"].lower() in (f"{h}.bsky.social", f"{h}.com"):
        return "same handle and name"
    return None


async def match(out: str = "data/bluesky-matches.csv") -> dict:
    async with session() as s:
        xs = (await s.scalars(select(Source).where(Source.channel == "X", Source.enabled.is_(True)))).all()
        have = {(x.extra or {}).get("x_source") for x in (await s.scalars(select(Source).where(Source.channel == CHANNEL))).all()}
    rows = []
    async with http_client() as client:
        for x in xs:
            if x.id in have:
                continue
            h = ((x.extra or {}).get("handle") or x.endpoint or "").lstrip("@")
            if not h:
                continue
            cands: dict[str, dict] = {}
            for q in {h, x.name}:
                try:
                    r = await client.get(f"{APPVIEW}/app.bsky.actor.searchActors", params={"q": q, "limit": 8})
                    for a in r.json().get("actors", []):
                        cands[a["did"]] = a
                except (httpx.HTTPError, ValueError):
                    continue
                await asyncio.sleep(0.3)
            for a in cands.values():
                if why := _evidence(h, x.name, a):
                    rows.append({"approve": "", "x_source": x.id, "x_handle": h, "name": x.name, "tier": x.tier or "",
                                 "bsky_handle": a["handle"], "did": a["did"], "evidence": why,
                                 "bio": clean_text(a.get("description") or "")[:200]})
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["approve", "x_source", "x_handle", "name", "tier", "bsky_handle", "did", "evidence", "bio"])
        w.writeheader()
        w.writerows(rows)
    return {"x_accounts": len(xs), "suggested": len(rows), "file": out}


async def add(rows: list[dict]) -> dict:
    n = 0
    async with session() as s:
        for r in rows:
            sid = f"bluesky:{r['bsky_handle'].lower()}"[:64]
            if await s.get(Source, sid):
                continue
            s.add(Source(id=sid, name=r.get("name") or r["bsky_handle"], channel=CHANNEL, kind="social",
                         url=f"https://bsky.app/profile/{r['bsky_handle']}", tier=r.get("tier") or "U",
                         extra={"did": r["did"], "handle": r["bsky_handle"], **({"x_source": r["x_source"]} if r.get("x_source") else {})},
                         access_method="bluesky", endpoint=r["did"], resolve_status="resolved", resolved_at=utcnow(),
                         params={"targets": [{"method": "bluesky", "endpoint": r["did"], "params": {}}]}, enabled=True))
            n += 1
        await s.commit()
    return {"added": n}


async def add_handle(handle: str, tier: str) -> dict:
    async with http_client() as client:
        a = (await get(client, f"{APPVIEW}/app.bsky.actor.getProfile", params={"actor": handle})).json()
    return await add([{"bsky_handle": a["handle"], "did": a["did"], "name": a.get("displayName") or a["handle"], "tier": tier}])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["match", "add", "add-handle", "listen"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--tier", default="U")
    a = ap.parse_args()
    if a.cmd == "match":
        print(json.dumps(asyncio.run(match(a.arg or "data/bluesky-matches.csv"))))
    elif a.cmd == "add":
        with open(a.arg) as f:
            rows = [r for r in csv.DictReader(f) if r.get("approve", "").strip().lower() in ("yes", "y", "1", "x")]
        print(json.dumps(asyncio.run(add(rows))))
    elif a.cmd == "add-handle":
        print(json.dumps(asyncio.run(add_handle(a.arg, a.tier))))
    else:
        asyncio.run(listen())


if __name__ == "__main__":
    main()

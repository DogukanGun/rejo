"""X as a push stream: backfill once, then an event the moment a tracked account posts.

  backfill   advanced search, 20 handles per query, over the last N days (one-time; then never again)
  sync       pack all tracked handles into twitterapi.io filter rules (`from:a OR from:b ...`, 255-char
             limit, ~13 handles each), one interval per tier, and reconcile them with the account:
             create missing, update changed, delete stale. Idempotent; run after the sheet changes.
  listen     one websocket (the API allows one per key); each pushed tweet is stored as an item,
             which publishes `item.new` on the event bus -> the realtime processor takes it from there.

Cost model (twitterapi.io bills a rule check like a search: $0.00015 minimum, + $0.00015 per tweet):
  checks/day = 86400 / interval per rule. Defaults: tier A 60s, B 300s, C/U 900s, X/off-stack 3600s.
  `python -m rejo.stream.x_stream plan` prints the rule set and the estimated daily cost before anything is created.

    uv run python -m rejo.stream.x_stream backfill --days 7
    uv run python -m rejo.stream.x_stream plan
    uv run python -m rejo.stream.x_stream sync
    uv run python -m rejo.stream.x_stream listen
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
from datetime import timedelta

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import FetchRun, Source, session
from rejo.fetchers import x_twitterapi
from rejo.fetchers.base import RawItem, http_client, parse_date, utcnow
from rejo.store.ingest import store_items

log = logging.getLogger("rejo.x_stream")

API = "https://api.twitterapi.io/oapi/tweet_filter"
WS_URL = "wss://ws.twitterapi.io/twitter/tweet/websocket"
TAG = "rejo"
RULE_MAX = 255
INTERVAL = {"A": 60, "B": 300, "C": 900, "U": 900, None: 900, "X": 3600, "offstack": 3600}
USD_PER_CHECK = 0.00015


def _key() -> str:
    k = settings().twitterapi_key
    if not k:
        raise SystemExit("TWITTERAPI_KEY is not set (twitterapi.io)")
    return k


async def tracked() -> list[Source]:
    async with session() as s:
        return list((await s.scalars(select(Source).where(Source.channel == "X", Source.enabled.is_(True)))).all())


def _handle(src: Source) -> str:
    return ((src.extra or {}).get("handle") or (src.url or "").rstrip("/").rsplit("/", 1)[-1]).lstrip("@")


def _bucket(src: Source) -> str:
    if (src.extra or {}).get("off_stack") and src.tier != "A":
        return "offstack"
    return src.tier if src.tier in INTERVAL else "U"


def plan_rules(sources: list[Source]) -> list[dict]:
    """Greedy-pack handles into <=255-char rules within each cadence bucket. Deterministic order."""
    buckets: dict[str, list[str]] = {}
    for src in sorted(sources, key=lambda x: _handle(x).lower()):
        h = _handle(src)
        if re.fullmatch(r"[A-Za-z0-9_]{1,15}", h):
            buckets.setdefault(_bucket(src), []).append(h)
    rules = []
    for b, handles in buckets.items():
        cur: list[str] = []
        for h in handles:
            cand = " OR ".join(f"from:{x}" for x in [*cur, h])
            if len(cand) > RULE_MAX and cur:
                rules.append((b, cur))
                cur = [h]
            else:
                cur.append(h)
        if cur:
            rules.append((b, cur))
    return [{"tag": f"{TAG}:{b}:{i:02d}", "value": " OR ".join(f"from:{h}" for h in hs),
             "interval_seconds": INTERVAL[b], "handles": hs}
            for i, (b, hs) in enumerate(rules)]


def cost_estimate(rules: list[dict], tweets_per_day: int = 1400) -> dict:
    checks = sum(86400 / r["interval_seconds"] for r in rules)
    return {"rules": len(rules), "checks_per_day": int(checks),
            "usd_per_day_checks": round(checks * USD_PER_CHECK, 2),
            "usd_per_day_tweets": round(tweets_per_day * x_twitterapi.USD_PER_TWEET, 2),
            "usd_per_month": round((checks * USD_PER_CHECK + tweets_per_day * x_twitterapi.USD_PER_TWEET) * 30, 0)}


async def sync() -> dict:
    want = {r["tag"]: r for r in plan_rules(await tracked())}
    h = {"X-API-Key": _key()}
    stats = {"created": 0, "updated": 0, "deleted": 0, "unchanged": 0}
    async with httpx.AsyncClient(timeout=30, headers=h) as c:
        have = {r["tag"]: r for r in (await c.get(f"{API}/get_rules")).json().get("rules", []) if str(r.get("tag", "")).startswith(f"{TAG}:")}
        for tag, r in want.items():
            cur = have.get(tag)
            body = {"tag": tag, "value": r["value"], "interval_seconds": r["interval_seconds"]}
            if cur is None:
                res = (await c.post(f"{API}/add_rule", json=body)).json()
                rule_id = res.get("rule_id")
                stats["created"] += 1
            elif cur.get("value") != r["value"] or float(cur.get("interval_seconds", 0)) != r["interval_seconds"] or not cur.get("is_effect"):
                rule_id = cur.get("rule_id")
                stats["updated"] += 1
            else:
                stats["unchanged"] += 1
                continue
            if rule_id:  # rules are created inactive; activate explicitly
                await c.post(f"{API}/update_rule", json={**body, "rule_id": rule_id, "is_effect": 1})
        for tag, cur in have.items():
            if tag not in want:
                await c.request("DELETE", f"{API}/delete_rule", json={"rule_id": cur.get("rule_id")})
                stats["deleted"] += 1
    log.info("rule sync: %s; %s", stats, cost_estimate(list(want.values())))
    return stats


async def backfill(days: int) -> dict:
    since = utcnow() - timedelta(days=days)
    srcs = await tracked()
    by_handle = {_handle(x).lower(): x for x in srcs}
    # Resumable: accounts already swept since the window start are skipped (no paying twice).
    handles = sorted(h for h, x in by_handle.items() if not x.last_fetched_at or x.last_fetched_at < since)
    stats = {"groups": 0, "tweets": 0, "new": 0, "usd": 0.0}
    async with http_client() as client:
        for i in range(0, len(handles), x_twitterapi.GROUP):
            group = handles[i : i + x_twitterapi.GROUP]
            try:
                out, usage = await x_twitterapi.fetch_group(client, group, since)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 402:
                    stats["stopped"] = f"twitterapi.io credits exhausted after {stats['groups']} groups; top up and re-run"
                    log.warning(stats["stopped"])
                    break
                raise
            stats["groups"] += 1
            stats["usd"] = round(stats["usd"] + usage["usd"], 4)
            from rejo import llm

            await llm.book("x_search_twitterapi", usage["usd"])  # booked per group, so an abort keeps the ledger true
            for h, items in out.items():
                src = by_handle[h]
                stats["tweets"] += len(items)
                stats["new"] += await store_items(src.id, items)
                async with session() as s:
                    s.add(FetchRun(source_id=src.id, status="ok" if items else "empty", n_items=len(items)))
                    (await s.get(Source, src.id)).last_fetched_at = utcnow()
                    await s.commit()
    log.info("backfill: %s", stats)
    return stats


def _item(t: dict) -> tuple[str, RawItem] | None:
    """A pushed tweet (rule-match `tweet` or stream `fast_tweet` shape) -> (handle, RawItem)."""
    author = t.get("author") or {}
    handle = (author.get("username") or author.get("userName") or t.get("screen_name") or "").lower()
    tid = str(t.get("id") or "")
    if not handle or not tid:
        return None
    created = parse_date(t.get("createdAt")) or (
        utcnow() if not t.get("created_ms") else parse_date(str(t["created_ms"] / 1000)) or utcnow())
    text = t.get("text") or ""
    return handle, RawItem(external_id=tid, title=re.sub(r"\s+", " ", text)[:140], body=text,
                           url=f"https://x.com/{handle}/status/{tid}", published_at=created, author=f"@{handle}",
                           kind="post", meta={"via": "twitterapi.io stream", "likes": t.get("likeCount")})


async def handle_message(raw: str, by_handle: dict[str, str]) -> int:
    msg = json.loads(raw)
    kind = msg.get("event_type")
    if kind in ("connected", "ping"):
        return 0
    tweets = msg.get("tweets") or ([msg["tweet"]] if msg.get("tweet") else [])
    n = 0
    for t in tweets:
        parsed = _item(t)
        if not parsed or parsed[0] not in by_handle:
            continue
        n += await store_items(by_handle[parsed[0]], [parsed[1]])  # publishes item.new
    return n


async def listen() -> None:
    import websockets

    from rejo import events
    from rejo.feeds import heartbeat

    by_handle = {_handle(x).lower(): x.id for x in await tracked()}
    while True:
        try:
            async with websockets.connect(WS_URL, additional_headers={"x-api-key": _key()},
                                          ping_interval=40, ping_timeout=30, max_size=2**22) as ws:
                log.info("x stream connected; tracking %s handles", len(by_handle))
                await events.publish("source.health", source_id="x-stream", status="connected")
                await heartbeat.beat("x", "connected", tracking=len(by_handle))
                next_beat = utcnow() + timedelta(minutes=1)
                async for raw in ws:
                    if utcnow() > next_beat:
                        await heartbeat.beat("x", "connected", tracking=len(by_handle))
                        next_beat = utcnow() + timedelta(minutes=1)
                    try:
                        if n := await handle_message(raw, by_handle):
                            log.info("x stream: %s new post(s)", n)
                    except (ValueError, KeyError) as exc:
                        log.warning("bad stream message: %s", exc)
        except Exception as exc:  # the API asks for >=90s before reconnecting
            code = getattr(exc, "code", None) or getattr(getattr(exc, "rcvd", None), "code", None)
            log.warning("x stream dropped (%s %s); reconnecting in 90s", type(exc).__name__, code)
            await events.publish("source.health", source_id="x-stream", status="disconnected")
            await heartbeat.beat("x", "disconnected", error=type(exc).__name__)
            await asyncio.sleep(90 if code != 1013 else 60)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "sync", "backfill", "listen"])
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    if a.cmd == "plan":
        rules = plan_rules(asyncio.run(tracked()))
        for r in rules:
            print(f"{r['tag']:<18} every {r['interval_seconds']:>5}s  {len(r['handles']):>2} handles  {r['value'][:90]}...")
        print(json.dumps(cost_estimate(rules), indent=1))
    elif a.cmd == "sync":
        asyncio.run(sync())
    elif a.cmd == "backfill":
        asyncio.run(backfill(a.days))
    else:
        asyncio.run(listen())


if __name__ == "__main__":
    main()

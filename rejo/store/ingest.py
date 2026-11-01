"""Fetch a source's targets and store what came back. Write-once and idempotent.

Items are keyed by content hash, so overlapping windows and re-runs insert
nothing twice. Every fetch writes a `fetch_runs` row (ok / empty / error), and
the capture guard flags a source whose yield collapses versus its own history,
which is how a silently broken feed gets noticed.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import FetchRun, Item, ReviewItem, Source, session
from rejo.fetchers import FETCHERS
from rejo.fetchers.base import FetchError, NeedsCredential, RawItem, Target, utcnow

log = logging.getLogger(__name__)

MAX_BODY = 200_000


def fetchable(src: Source) -> list[dict]:
    targets = (src.params or {}).get("targets") or []
    return [t for t in targets if t.get("method") in FETCHERS] if src.enabled else []


async def fetch_source(client: httpx.AsyncClient, src: Source, window_days: int | None = None) -> FetchRun:
    started = time.monotonic()
    since = src.last_fetched_at - timedelta(hours=6) if src.last_fetched_at else utcnow() - timedelta(
        days=window_days or settings().fetch_window_days)
    items: list[RawItem] = []
    errors: list[str] = []
    state = dict(src.feed_state or {})
    for t in fetchable(src):
        target = Target(source_id=src.id, name=src.name, endpoint=t.get("endpoint"), params=t.get("params", {}), since=since,
                        state=state)
        try:
            items += await FETCHERS[t["method"]].fetch(client, target)
        except NeedsCredential as exc:
            errors.append(f"needs {exc}")
        except (FetchError, httpx.HTTPError, ValueError, KeyError) as exc:
            errors.append(f"{t['method']}: {type(exc).__name__}: {str(exc)[:200]}")
        except Exception as exc:  # a parser bug in one fetcher must not stop the run
            log.exception("fetcher %s crashed on %s", t["method"], src.id)
            errors.append(f"{t['method']}: crash {type(exc).__name__}")
    n_new = await store_items(src.id, items)
    not_modified = state.pop("not_modified", 0)
    status = "error" if errors and not items else ("ok" if items else ("not_modified" if not_modified else "empty"))
    run = FetchRun(source_id=src.id, status=status, n_items=len(items), n_new=n_new,
                   latency_ms=int((time.monotonic() - started) * 1000), error="; ".join(errors) or None)
    async with session() as s:
        s.add(run)
        db_src = await s.get(Source, src.id)
        if status != "error":
            db_src.last_fetched_at = utcnow()
        from rejo.feeds.cadence import after_fetch

        db_src.feed_state = state
        after_fetch(db_src, n_new, error=status == "error")
        if status != "not_modified":
            await _capture_guard(s, src.id, len(items))
        await s.commit()
    return run


async def store_items(source_id: str, items: list[RawItem]) -> int:
    if not items:
        return 0
    rows = {}
    for it in items:
        if not it.title or not it.url:
            continue
        rows[it.hash] = {
            "content_hash": it.hash, "source_id": source_id, "external_id": it.external_id[:500],
            "kind": it.kind, "title": it.title[:1000], "body": (it.body or "")[:MAX_BODY], "url": it.url[:2000],
            "author": (it.author or None) and it.author[:300], "published_at": it.published_at, "meta": it.meta,
            # Headlines, markets and datasets carry no prose worth extracting from row by row.
            "extract_status": "pending" if _extractable(it) else "skipped",
        }
    async with session() as s:
        res = await s.execute(insert(Item).values(list(rows.values())).on_conflict_do_nothing(
            index_elements=[Item.content_hash]).returning(Item.id))
        ids = [r[0] for r in res.all()]
        await s.commit()
    if ids:
        from rejo import events

        await events.publish("item.new", source_id=source_id, item_ids=ids)
    return len(ids)


def _extractable(it: RawItem) -> bool:
    if it.kind in ("market", "dataset"):
        return True  # one compact item per snapshot; the extractor turns it into quantitative claims
    if it.kind == "post":  # tweets and posts are short by nature; the keyword gate filters the noise
        return len(it.body or it.title) >= 30
    return len(it.title) + len(it.body or "") >= 80


async def _capture_guard(s, source_id: str, n_now: int) -> None:
    """A source that used to yield and now yields nothing three runs running goes to review."""
    recent = (await s.execute(
        select(FetchRun.n_items).where(FetchRun.source_id == source_id, FetchRun.status != "not_modified").order_by(FetchRun.started_at.desc()).limit(10)
    )).scalars().all()
    if n_now == 0 and len(recent) >= 5 and sum(recent[:3]) == 0 and sum(recent[3:]) > 0:
        exists = await s.scalar(select(func.count()).select_from(ReviewItem).where(
            ReviewItem.kind == "source", ReviewItem.ref == source_id, ReviewItem.status == "open"))
        if not exists:
            s.add(ReviewItem(kind="source", ref=source_id, payload={"reason": "yield collapsed to zero", "history": recent}))


async def fetch_all(channel: str | None = None, ids: list[str] | None = None, window_days: int | None = None) -> list[FetchRun]:
    from rejo.fetchers.base import http_client

    async with session() as s:
        q = select(Source).where(Source.enabled.is_(True))
        if channel:
            q = q.where(Source.channel == channel)
        if ids:
            q = q.where(Source.id.in_(ids))
        sources = [x for x in (await s.scalars(q)).all() if fetchable(x) and x.channel != "X"]
    log.info("fetching %s sources", len(sources))
    sem = asyncio.Semaphore(settings().fetch_concurrency)
    runs: list[FetchRun] = []
    async with http_client() as client:
        async def one(src: Source) -> None:
            async with sem:
                try:
                    runs.append(await asyncio.wait_for(fetch_source(client, src, window_days), timeout=300))
                except TimeoutError:
                    log.warning("fetch timeout: %s", src.id)

        await asyncio.gather(*(one(x) for x in sources))
    return runs


async def fetch_x(max_calls: int | None = None) -> dict:
    """Sweep due X accounts, highest tier first, until the daily X budget is spent.

    Backend: twitterapi.io (20 handles/query, ~$0.15 per 1k tweets) when TWITTERAPI_KEY is set,
    else xAI x_search (10 handles/call, posts verified via X syndication)."""
    from rejo.fetchers import x_grok, x_twitterapi
    from rejo.fetchers.base import http_client

    s_ = settings()
    if s_.x_mode == "stream" or (s_.x_mode == "auto" and s_.twitterapi_key):
        from rejo.feeds import heartbeat

        # Only trust the push stream when it is actually listening; a key alone used to switch X off entirely.
        if await heartbeat.alive("x"):
            return {"skipped": "X arrives by push (rejo.stream.x_stream listen); polling would pay twice"}
        log.warning("x stream is configured but not listening; polling X instead")
    provider = s_.x_provider if s_.x_provider != "auto" else ("twitterapi" if s_.twitterapi_key else "xai")
    backend = x_twitterapi if provider == "twitterapi" else x_grok
    group_size = x_twitterapi.GROUP if provider == "twitterapi" else x_grok.MAX_HANDLES
    if provider == "xai" and not s_.xai_api_key:
        return {"skipped": "no X backend key (TWITTERAPI_KEY or XAI_API_KEY)"}
    now = utcnow()
    async with session() as s:
        rows = (await s.scalars(select(Source).where(Source.channel == "X", Source.enabled.is_(True)))).all()
    due = [x for x in rows if x_grok.due(x.tier, bool((x.extra or {}).get("off_stack")), x.last_fetched_at, now)]
    # Highest tier first so a spend cap cuts the least valuable accounts.
    rank = {"A": 0, "B": 1, "C": 2, "U": 3, None: 4, "X": 5}
    due.sort(key=lambda x: (rank.get(x.tier, 4), x.last_fetched_at or now - timedelta(days=3650)))
    calls = max_calls or s_.x_max_calls_per_run
    groups: dict[str, list[Source]] = {}
    for x in due:  # group by window start so one call has one date range
        since = x.last_fetched_at or now - timedelta(days=s_.fetch_window_days)
        groups.setdefault(since.date().isoformat(), []).append(x)
    batches = [g[i : i + group_size] for g in groups.values() for i in range(0, len(g), group_size)][:calls]
    from rejo import llm

    stats = {"provider": provider, "due": len(due), "calls": 0, "items": 0, "new": 0, "dropped_unverified": 0, "usd": 0.0,
             "budget_stop": False}
    async with http_client() as client:
        for batch in batches:
            if await llm.spent_today("x_search") >= s_.x_daily_budget_usd:
                stats["budget_stop"] = True
                break
            handles = [(x.extra or {}).get("handle") or x.endpoint for x in batch]
            since = batch[0].last_fetched_at or now - timedelta(days=s_.fetch_window_days)
            started = time.monotonic()
            try:
                by_handle, usage = await backend.fetch_group(client, handles, since)
                err = None
            except (httpx.HTTPError, NeedsCredential, ValueError) as exc:
                by_handle, usage, err = {}, {}, f"x via {provider}: {type(exc).__name__}: {str(exc)[:200]}"
            stats["calls"] += 1
            stats["dropped_unverified"] += usage.get("dropped_unverified", 0)
            if usage.get("usd"):
                stats["usd"] = round(stats["usd"] + usage["usd"], 4)
                await llm.book(f"x_search_{provider}", usage["usd"])
            ms = int((time.monotonic() - started) * 1000)
            for x, h in zip(batch, handles):
                items = by_handle.get((h or "").lower(), [])
                n_new = await store_items(x.id, items)
                stats["items"] += len(items)
                stats["new"] += n_new
                async with session() as s:
                    s.add(FetchRun(source_id=x.id, status="error" if err else ("ok" if items else "empty"),
                                   n_items=len(items), n_new=n_new, latency_ms=ms // len(batch), error=err))
                    if not err:
                        (await s.get(Source, x.id)).last_fetched_at = now
                    await s.commit()
    log.info("x sweep: %s", stats)
    return stats

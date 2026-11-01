import hashlib
import hmac
from datetime import timedelta

import httpx
import respx

from rejo.db import Source, session
from rejo.feeds import cadence
from rejo.fetchers.apis import _market_snapshots
from rejo.fetchers.base import Target, cond_get, http_client, utcnow
from rejo.fetchers.rss import websub_hub
from rejo.stream.bluesky import _evidence, to_item

FEED = """<?xml version="1.0"?><rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>t</title>
<atom:link rel="hub" href="https://pubsubhubbub.appspot.com/"/><atom:link rel="self" href="https://ex.com/feed"/>
<item><title>Hello world, a long enough title</title><link>https://ex.com/a</link><pubDate>Sat, 24 Oct 2026 10:00:00 GMT</pubDate>
<description>Body text that is long enough to be extracted later on.</description></item></channel></rss>"""


def _target(**kw):
    return Target(source_id="s", name="s", endpoint="https://ex.com/feed", params={}, since=utcnow() - timedelta(days=30), **kw)


@respx.mock
async def test_conditional_get_sends_validators_and_treats_304_as_nothing_new():
    route = respx.get("https://ex.com/feed").mock(side_effect=[
        httpx.Response(200, text=FEED, headers={"etag": '"v1"', "last-modified": "Sat, 24 Oct 2026 10:00:00 GMT"}),
        httpx.Response(304)])
    t = _target()
    async with http_client() as c:
        assert (await cond_get(c, "https://ex.com/feed", t)) is not None
        assert t.state["http"]["https://ex.com/feed"]["etag"] == '"v1"'
        assert (await cond_get(c, "https://ex.com/feed", t)) is None
    assert route.calls[1].request.headers["if-none-match"] == '"v1"'
    assert t.state["not_modified"] == 1
    assert t.state["http"]["https://ex.com/feed"]["etag"] == '"v1"'   # validators kept after a 304


def test_feed_hub_discovery():
    assert websub_hub(FEED) == ("https://pubsubhubbub.appspot.com/", "https://ex.com/feed")
    assert websub_hub(FEED.replace('rel="hub"', 'rel="other"')) is None


def _src(**kw):
    return Source(id="x", name="x", channel=kw.pop("channel", "Trade press"), tier=kw.pop("tier", "B"),
                  params={"targets": kw.pop("targets", [{"method": "rss", "endpoint": "https://ex.com/feed"}])},
                  feed_state=kw.pop("feed_state", {}), misses=0, **kw)


def test_cadence_speeds_up_on_news_and_backs_off_when_quiet():
    s = _src()
    assert cadence.base_interval(s) == 900
    cadence.after_fetch(s, 3)
    assert s.poll_seconds == 450
    for _ in range(10):
        cadence.after_fetch(s, 3)
    assert s.poll_seconds == cadence.FLOOR
    for _ in range(40):
        cadence.after_fetch(s, 0)
    assert s.poll_seconds == cadence.CAP
    assert s.next_fetch_at > utcnow()


def test_cadence_respects_slow_hosts_wires_and_websub():
    g = _src(tier="C", targets=[{"method": "rss", "endpoint": "https://news.google.com/rss/search?q=x"}])
    for _ in range(5):
        cadence.after_fetch(g, 2)
    assert g.poll_seconds == 1800          # Google News never below 30 min
    w = _src(targets=[{"method": "rss", "endpoint": "https://www.globenewswire.com/RssFeed/x"}])
    assert cadence.base_interval(w) == 120
    p = _src(feed_state={"websub": {"active": True}})
    cadence.after_fetch(p, 1)
    assert p.poll_seconds == cadence.WEBSUB_SAFETY


def test_market_items_only_on_new_day_or_big_moves():
    state: dict = {}

    def snap(p):
        return _market_snapshots([({}, {"id": 1, "p": p})], title=lambda e, m: "Will X happen", price=lambda m: m["p"],
                                 url=lambda e, m: "https://pm/x", mid=lambda m: m["id"], extra=lambda m: {},
                                 venue="Polymarket", state=state)

    assert len(snap(0.40)) == 1
    assert snap(0.42) == []                # 2 points: no new item
    assert len(snap(0.47)) == 1            # 7 points: news


async def test_websub_verify_and_signed_push(monkeypatch):
    from rejo.api.app import app
    from rejo.config import settings

    monkeypatch.setattr(settings(), "websub_secret", "s3cret")
    monkeypatch.setattr(settings(), "public_hook_url", "https://app.example/hooks")
    async with session() as s:
        s.add(Source(id="blog", name="Blog", channel="Vendor blogs", endpoint="https://ex.com/feed", enabled=True,
                     params={"targets": [{"method": "rss", "endpoint": "https://ex.com/feed"}]},
                     feed_state={"websub": {"hub": "https://hub", "topic": "https://ex.com/feed"}}))
        await s.commit()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    r = await c.get("/hooks/websub/blog", params={"hub.mode": "subscribe", "hub.topic": "https://ex.com/feed",
                                           "hub.challenge": "abc", "hub.lease_seconds": "3600"})
    assert r.status_code == 200 and r.text == "abc"
    assert (await c.get("/hooks/websub/blog", params={"hub.mode": "subscribe", "hub.topic": "https://evil/feed",
                                                     "hub.challenge": "x"})).status_code == 404
    from rejo.feeds.websub import secret_for

    body = FEED.encode()
    bad = await c.post("/hooks/websub/blog", content=body, headers={"x-hub-signature": "sha1=deadbeef"})
    assert bad.status_code == 202
    from sqlalchemy import func, select

    from rejo.db import Item

    async with session() as s:
        assert await s.scalar(select(func.count()).select_from(Item)) == 0
        assert (await s.get(Source, "blog")).feed_state["websub"]["active"] is True
    sig = hmac.new(secret_for("blog").encode(), body, hashlib.sha1).hexdigest()
    assert (await c.post("/hooks/websub/blog", content=body, headers={"x-hub-signature": f"sha1={sig}"})).status_code == 202
    async with session() as s:
        assert await s.scalar(select(func.count()).select_from(Item)) == 1


def test_bluesky_post_to_item_and_strict_matching():
    it = to_item("did:plc:a", "ann.bsky.social", "3k", {"text": "TSMC raised capex guidance to $50B for 2027",
                                                        "createdAt": "2026-10-24T10:00:00Z"})
    assert it.url == "https://bsky.app/profile/did:plc:a/post/3k" and it.kind == "post"
    assert to_item("did:plc:a", "a", "1", {"text": "reply to someone else here, long text",
                                           "reply": {"parent": {"uri": "at://did:plc:other/app.bsky.feed.post/1"}}}) is None
    assert _evidence("gavinsbaker", "Gavin Baker", {"handle": "gavinbaker22.bsky.social", "displayName": "Gavin Baker",
                                                    "description": "Just a person"}) is None
    assert _evidence("gavinsbaker", "Gavin Baker (@GavinSBaker)", {"handle": "gb.bsky.social", "displayName": "Gavin Baker",
                                                                   "description": "also at x.com/gavinsbaker"}) is not None
    assert _evidence("wsj", "The Wall Street Journal (@WSJ)", {"handle": "rep.bsky.social", "displayName": "Jean E",
                                                              "description": "Reporter at The Wall Street Journal @WSJ"}) is None
    assert _evidence("billackman", "Bill Ackman", {"handle": "b.bsky.social", "displayName": "Bill Ackman",
                                                  "description": "Mirror posts https://x.com/billackman"}) is None


async def test_x_polls_when_stream_configured_but_not_listening(monkeypatch):
    from rejo.config import settings
    from rejo.feeds import heartbeat
    from rejo.store import ingest

    monkeypatch.setattr(settings(), "x_mode", "stream")
    monkeypatch.setattr(settings(), "x_provider", "xai")
    monkeypatch.setattr(settings(), "xai_api_key", "")
    out = await ingest.fetch_x()
    assert "push" not in str(out.get("skipped"))     # no heartbeat: falls through to polling
    await heartbeat.beat("x", "connected")
    assert "push" in (await ingest.fetch_x())["skipped"]


async def test_tidy_queue_supersedes_old_market_snapshots_and_expires_old_headlines():
    from sqlalchemy import select

    from rejo.db import Item
    from rejo.evidence.extract import tidy_queue

    now = utcnow()
    async with session() as s:
        s.add(Source(id="pm", name="pm", channel="Prediction markets", params={}))
        s.add(Source(id="news", name="news", channel="Company news", params={}))
        s.add(Source(id="sec", name="sec", channel="Filings & IR", params={}))
        await s.flush()
        for i, (src, kind, age, mid) in enumerate([("pm", "market", 2, "m1"), ("pm", "market", 1, "m1"), ("pm", "market", 3, "m2"),
                                                   ("news", "article", 10, None), ("news", "article", 1, None),
                                                   ("sec", "filing", 10, None)]):
            s.add(Item(content_hash=f"h{i}", source_id=src, external_id=str(i), kind=kind, title=f"t{i}", url=f"u{i}",
                       published_at=now - timedelta(days=age), meta={"market_id": mid} if mid else {}, extract_status="pending"))
        await s.commit()
    assert await tidy_queue() == {"superseded_markets": 1, "stale": 1}
    async with session() as s:
        st = dict((await s.execute(select(Item.external_id, Item.extract_status))).all())
    assert st == {"0": "superseded", "1": "pending", "2": "pending", "3": "stale", "4": "pending", "5": "pending"}

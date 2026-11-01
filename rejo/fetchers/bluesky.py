"""Bluesky public AppView: one account's recent posts (no key). The live path is rejo/stream/bluesky.py (Jetstream);
this fetcher is the poller's safety net and backfill."""

from __future__ import annotations

from rejo.fetchers.base import RawItem, Target, clean_text, get, parse_date, utcnow

APPVIEW = "https://public.api.bsky.app/xrpc"
JETSTREAM = ("wss://jetstream2.us-east.bsky.network/subscribe", "wss://jetstream1.us-west.bsky.network/subscribe")
CHANNEL = "Bluesky"


def post_url(did: str, rkey: str) -> str:
    return f"https://bsky.app/profile/{did}/post/{rkey}"


def to_item(did: str, handle: str, rkey: str, rec: dict) -> RawItem | None:
    """A post record (Jetstream commit or AppView feed) -> RawItem. Replies to others and empty posts are skipped."""
    text = (rec.get("text") or "").strip()
    reply = (rec.get("reply") or {}).get("parent", {}).get("uri", "")
    if reply and f"//{did}/" not in reply:
        return None
    ext = ((rec.get("embed") or {}).get("external") or (rec.get("embed") or {}).get("media", {}).get("external") or {})
    body = "\n".join(x for x in (text, ext.get("title"), ext.get("description"), ext.get("uri")) if x)
    if len(body) < 20:
        return None
    first = clean_text(text.split("\n", 1)[0]) or clean_text(ext.get("title") or "")
    return RawItem(external_id=f"at://{did}/app.bsky.feed.post/{rkey}", title=first[:280], url=post_url(did, rkey),
                   published_at=parse_date(rec.get("createdAt")) or utcnow(), body=body, author=handle, kind="post",
                   meta={"did": did, "handle": handle, **({"link": ext["uri"]} if ext.get("uri") else {})})


class BlueskyFetcher:
    """Poll one account's recent posts from the public AppView. endpoint: the DID."""

    method = "bluesky"

    async def fetch(self, client, target: Target) -> list[RawItem]:
        data = (await get(client, f"{APPVIEW}/app.bsky.feed.getAuthorFeed",
                          params={"actor": target.endpoint, "limit": 50, "filter": "posts_no_replies"})).json()
        out = []
        for f in data.get("feed", []):
            p = f.get("post") or {}
            if f.get("reason"):   # reposts
                continue
            it = to_item(p["author"]["did"], p["author"]["handle"], p["uri"].rsplit("/", 1)[-1], p.get("record") or {})
            if it and it.published_at >= target.since:
                out.append(it)
        return out



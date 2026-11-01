"""Where each long-running stream says it is alive: a disabled `stream:<name>` row in sources (never polled), whose
feed_state holds status, last beat and counts. The X poller reads it to know whether the paid stream is really
listening, and the ops page shows it."""

from __future__ import annotations

from datetime import timedelta

from rejo.db import Source, session
from rejo.fetchers.base import parse_date, utcnow

NAMES = {"x": "X stream (twitterapi.io)", "bluesky": "Bluesky Jetstream", "poller": "Feed poller", "websub": "WebSub"}


async def beat(name: str, status: str = "connected", **extra) -> None:
    sid = f"stream:{name}"
    async with session() as s:
        row = await s.get(Source, sid)
        if row is None:
            row = Source(id=sid, name=NAMES.get(name, name), channel="Streams", kind="stream", enabled=False,
                         resolve_status="manual", params={}, feed_state={})
            s.add(row)
        st = dict(row.feed_state or {})
        st.update(status=status, beat=utcnow().isoformat(), **extra)
        if status == "connected" and st.get("since_status") != "connected":
            st["connected_at"] = utcnow().isoformat()
        st["since_status"] = status
        row.feed_state = st
        await s.commit()


async def alive(name: str, within: timedelta = timedelta(minutes=5)) -> bool:
    async with session() as s:
        row = await s.get(Source, f"stream:{name}")
    st = (row.feed_state or {}) if row else {}
    b = parse_date(st.get("beat"))
    return bool(b and st.get("status") == "connected" and utcnow() - b < within)

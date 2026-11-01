import asyncio
import json

from rejo import events
from rejo.db import Item, Source, session
from rejo.stream import x_stream
from sqlalchemy import select


async def _collect(n, out):
    async for ev in events.subscribe():
        out.append(ev)
        if len(out) >= n:
            return


async def test_pushed_tweet_becomes_item_and_event():
    async with session() as s:
        s.add(Source(id="x:dylan522p", name="Dylan", channel="X", tier="A", extra={"handle": "dylan522p"}))
        await s.commit()
    got: list = []
    task = asyncio.create_task(_collect(1, got))
    await asyncio.sleep(0.5)  # listener attached
    msg = {"event_type": "tweet", "rule_id": "r1", "rule_tag": "rejo:A:00", "tweets": [
        {"id": "999", "text": "SK hynix says HBM4 contract pricing is up 20% for 2027", "createdAt": "Mon Oct 12 07:00:30 +0000 2026",
         "author": {"username": "dylan522p"}},
        {"id": "1000", "text": "untracked", "createdAt": "Mon Oct 12 07:00:30 +0000 2026", "author": {"username": "nobody"}}]}
    n = await x_stream.handle_message(json.dumps(msg), {"dylan522p": "x:dylan522p"})
    assert n == 1
    # duplicate delivery (the API may resend) is a no-op
    assert await x_stream.handle_message(json.dumps(msg), {"dylan522p": "x:dylan522p"}) == 0
    await asyncio.wait_for(task, 5)
    assert got[0]["kind"] == "item.new" and got[0]["source_id"] == "x:dylan522p"
    async with session() as s:
        item = (await s.scalars(select(Item))).one()
        assert item.url == "https://x.com/dylan522p/status/999" and item.extract_status == "pending"
    assert await x_stream.handle_message(json.dumps({"event_type": "ping", "timestamp": 1}), {}) == 0


def test_rule_packing_respects_limit():
    srcs = [Source(id=f"x:{i}", name=str(i), channel="X", tier="A" if i % 3 else "C",
                   extra={"handle": f"handle_{i:04d}"}) for i in range(100)]
    rules = x_stream.plan_rules(srcs)
    assert all(len(r["value"]) <= 255 for r in rules)
    assert sum(len(r["handles"]) for r in rules) == 100
    assert {r["interval_seconds"] for r in rules} == {60, 900}

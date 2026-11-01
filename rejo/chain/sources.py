"""Crypto news and primary blogs, registered like rejo's v2 source list (the resolver probes each feed before anything is
fetched). Extracted claims resolve to the blockchain entities through their aliases, so theses get narrative evidence
next to the on-chain numbers."""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert

from rejo.db import Source, session

FEEDS = [  # id, name, feed, tier, kind
    ("crypto:the-block", "The Block", "https://www.theblock.co/rss.xml", "B", "news"),
    ("crypto:coindesk", "CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", "B", "news"),
    ("crypto:blockworks", "Blockworks", "https://blockworks.co/feed", "B", "news"),
    ("crypto:decrypt", "Decrypt", "https://decrypt.co/feed", "C", "news"),
    ("crypto:the-defiant", "The Defiant", "https://thedefiant.io/api/feed", "C", "news"),
    ("crypto:ethereum-blog", "Ethereum Foundation blog", "https://blog.ethereum.org/feed.xml", "A", "primary"),
]


async def ensure(resolve: bool = True) -> dict:
    async with session() as s:
        for sid, name, feed, tier, kind in FEEDS:
            st = insert(Source).values(id=sid, name=name, channel="Trade press", url=feed, sector="Digital Assets", tier=tier,
                                       kind=kind, themes=["crypto"], notes="blockchain coverage",
                                       extra={"spec": {"targets": [{"method": "rss", "endpoint": feed}]}, "v2": True},
                                       layers=[], resolve_status="unresolved")
            await s.execute(st.on_conflict_do_nothing())
        await s.commit()
    if not resolve:
        return {"sources": len(FEEDS)}
    from rejo.sources.resolve import run

    res = await run(None, None, False, [f[0] for f in FEEDS])
    return {"sources": len(FEEDS), "resolved": sum(r.get("status") == "resolved" for r in res)}

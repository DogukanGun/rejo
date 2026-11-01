"""How often each source is polled. A source starts from what it is (wire, regulator, tier) and then earns its pace:
a fetch that brought something new halves the interval, a run of empty fetches stretches it. A 304 costs the
publisher next to nothing, so the floor can be one minute without being rude."""

from __future__ import annotations

import random
from datetime import timedelta

from rejo.fetchers.base import utcnow

FLOOR = 60
CAP = 6 * 3600
WEBSUB_SAFETY = 6 * 3600          # a feed whose hub pushes to us is only polled as a safety net
FAST_CHANNELS = {"Regulators": 120, "Filings & IR": 120, "Macro & central banks": 300, "Prediction markets": 300,
                 "Hacker News": 300}
TIER = {"A": 300, "B": 900, "C": 1800, "U": 1800, "X": 3600}
SLOW_HOSTS = {"news.google.com": 1800, "www.reddit.com": 1800, "reddit.com": 1800, "export.arxiv.org": 6 * 3600,
              "api.openalex.org": 6 * 3600, "api.github.com": 3600}
SLOW_METHODS = {"openalex": 6 * 3600, "arxiv": 6 * 3600, "huggingface": 3 * 3600, "openrouter": 6 * 3600,
                "pkgstats": 12 * 3600, "bluesky": 6 * 3600, "web_page": 3600, "web_links": 1800}
WIRES = ("businesswire.com", "globenewswire.com", "prnewswire.com")


def _targets(src) -> list[dict]:
    return (src.params or {}).get("targets") or []


def base_interval(src) -> int:
    """Starting interval, and the slowest a productive source falls back to."""
    from urllib.parse import urlparse

    ts = _targets(src)
    urls = [t.get("endpoint") or "" for t in ts]
    if any(w in u for u in urls for w in WIRES):
        return 120
    slow = [SLOW_METHODS[t.get("method")] for t in ts if t.get("method") in SLOW_METHODS]
    slow += [SLOW_HOSTS[h] for h in (urlparse(u).hostname or "" for u in urls) if h in SLOW_HOSTS]
    if slow:
        return max(slow)
    return FAST_CHANNELS.get(src.channel, TIER.get(src.tier or "", 1800))


def floor(src) -> int:
    """Hosts that ask for slow crawling never go below their base interval."""
    b = base_interval(src)
    return b if b >= 1800 else FLOOR


def after_fetch(src, n_new: int, error: bool = False) -> None:
    """Set poll_seconds / next_fetch_at after a fetch (mutates the ORM row)."""
    base = base_interval(src)
    cur = src.poll_seconds or base
    if (src.feed_state or {}).get("websub", {}).get("active"):
        nxt, src.misses = WEBSUB_SAFETY, 0
    elif error:
        src.misses = (src.misses or 0) + 1
        nxt = min(CAP, max(cur, base) * 2)
    elif n_new > 0:
        src.misses = 0
        nxt = max(floor(src), cur // 2)
    else:
        src.misses = (src.misses or 0) + 1
        # Drift back to base first, then stretch after several empty polls in a row.
        nxt = min(CAP, max(cur, base) if src.misses < 4 else int(cur * 1.5))
    src.poll_seconds = nxt
    # Jitter so a thousand sources do not line up on the same second.
    src.next_fetch_at = utcnow() + timedelta(seconds=nxt * random.uniform(0.9, 1.1))

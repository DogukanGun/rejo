"""Shared origin. A wire story reprinted on ten sites, or a news piece that only restates a report, is one piece of
evidence, not ten. Two documents share an origin when their canonical URLs match, their text is a near copy, or one
names the other as its source ("according to Reuters", "a report by TrendForce")."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|ref_src$|cmpid$|ncid$|s_cid$|_hs|mkt_tok$|guccounter$)", re.I)
UPSTREAM = re.compile(
    r"\b(?:according to|as reported by|first reported by|citing|cited by|reported by|a report (?:from|by)|"
    r"data from|figures from|told)\s+(?:the\s+)?([A-Z][\w&.\-]+(?:\s+[A-Z][\w&.\-]+){0,3})")
WIRES = {"reuters", "bloomberg", "associated press", "ap", "afp", "dow jones", "trendforce", "digitimes", "nikkei",
         "the information", "counterpoint", "idc", "gartner", "semianalysis", "jefferies", "morgan stanley",
         "goldman sachs", "bernstein", "ubs", "citi", "jpmorgan"}
SHINGLE = 8


def canonical_url(url: str) -> str:
    """Lower-case scheme and host, no www, no fragment, no tracking parameters, no trailing slash."""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    host = (p.hostname or "").lower().removeprefix("www.")
    if p.port and p.port not in (80, 443):
        host = f"{host}:{p.port}"
    q = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not TRACKING.match(k)))
    path = re.sub(r"/+$", "", p.path) or "/"
    scheme = "https" if p.scheme.lower() in ("http", "https", "") else p.scheme.lower()
    return urlunsplit((scheme, host, path, q, ""))


def domain(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    parts = host.split(".")
    # registrable domain, good enough for publishers (co.uk, com.au handled)
    if len(parts) >= 3 and parts[-2] in ("co", "com", "net", "org", "ac", "gov") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def shingles(text: str, k: int = SHINGLE) -> set[int]:
    w = _words(text)[:4000]
    return {hash(" ".join(w[i:i + k])) for i in range(max(0, len(w) - k + 1))}


def near_copy(a: str, b: str, threshold: float = 0.5) -> bool:
    """Jaccard on 8-word shingles: syndicated copies score far above 0.5, independent write-ups near 0."""
    sa, sb = shingles(a), shingles(b)
    if not sa or not sb:
        return False
    return len(sa & sb) / min(len(sa), len(sb)) >= threshold


def upstream(text: str) -> str | None:
    """The outlet/report a document says it relies on, if it is a known primary reporter."""
    for m in UPSTREAM.finditer(text[:6000]):
        name = m.group(1).strip().rstrip(".").lower()
        for w in WIRES:
            if name == w or name.startswith(w + " ") or name.startswith(w + "'"):
                return w
    return None


def fingerprint(text: str) -> str:
    """Stable key for a body of text: the hash of its first 60 normalised words."""
    return hashlib.sha256(" ".join(_words(text)[:60]).encode()).hexdigest()[:24]


def origin_key(url: str, text: str | None) -> str:
    """Origin for a document on its own. Near-copies across documents are merged later by `merge`."""
    if text and (up := upstream(text)):
        return f"wire:{up}"
    return f"doc:{fingerprint(text) if text else canonical_url(url)}"


def merge(docs: list[tuple[str, str, str]]) -> dict[str, str]:
    """[(id, origin_key, text)] -> id -> merged origin. Near-copies take the first document's origin."""
    out: dict[str, str] = {}
    seen: list[tuple[str, str]] = []
    for did, key, text in docs:
        for okey, otext in seen:
            if key == okey or (text and otext and near_copy(text, otext)):
                out[did] = okey
                break
        else:
            out[did] = key
            seen.append((key, text or ""))
    return out

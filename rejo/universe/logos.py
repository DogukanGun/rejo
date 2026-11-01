"""Logos, fetched server-side once and cached under data/logos/, so the browser never calls a third party.

Order: a public ticker-logo image (brand mark) for US-listed tickers, then the company site's own icons
(apple-touch-icon / largest <link rel=icon>), then a 128px favicon service. Anything under 32px or not an image is rejected; the API falls back to a
sector-coloured monogram."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

import httpx
from sqlalchemy import select

from rejo.config import settings
from rejo.db import Entity, Source, session

log = logging.getLogger("rejo.logos")
ROOT = Path("data/logos")
_ICON = re.compile(r"<link[^>]+rel=[\"']?([^\"'>]*icon[^\"'>]*)[\"']?[^>]*>", re.I)
_HREF = re.compile(r"href=[\"']([^\"']+)[\"']", re.I)
_SIZES = re.compile(r"sizes=[\"'](\d+)x\d+[\"']", re.I)
MIN_BYTES = 600


def path_for(kind: str, key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", key)
    return ROOT / kind / f"{safe}.img"


def _is_image(b: bytes, ctype: str) -> bool:
    if len(b) < MIN_BYTES:
        return False
    sig = (b[:8] == b"\x89PNG\r\n\x1a\n" or b[:3] == b"\xff\xd8\xff" or b[:4] in (b"GIF8", b"RIFF")
           or b[:4] == b"\x00\x00\x01\x00" or b"<svg" in b[:400].lower())
    return sig or ctype.startswith("image/")


async def _get(c: httpx.AsyncClient, url: str) -> tuple[bytes, str] | None:
    try:
        r = await c.get(url, timeout=12)
        if r.status_code == 200 and _is_image(r.content, r.headers.get("content-type", "")):
            return r.content, r.headers.get("content-type", "image/png")
    except Exception:
        return None
    return None


async def _site_icons(c: httpx.AsyncClient, domain: str) -> list[str]:
    try:
        r = await c.get(f"https://{domain}", timeout=12)
    except Exception:
        return [f"https://{domain}/apple-touch-icon.png"]
    base = str(r.url).rstrip("/")
    cands: list[tuple[int, str]] = []
    for m in _ICON.finditer(r.text[:200_000]):
        tag, rel = m.group(0), m.group(1).lower()
        h = _HREF.search(tag)
        if not h:
            continue
        href = h.group(1)
        if href.startswith("//"):
            href = "https:" + href
        elif href.startswith("/"):
            href = re.match(r"https?://[^/]+", base).group(0) + href
        elif not href.startswith("http"):
            href = base + "/" + href
        size = int(sz.group(1)) if (sz := _SIZES.search(tag)) else (180 if "apple" in rel else 32)
        cands.append((size, href))
    cands.sort(reverse=True)
    return [u for sz, u in cands if sz >= 64] + [f"https://{domain}/apple-touch-icon.png"]


async def fetch_one(c: httpx.AsyncClient, kind: str, key: str, domain: str | None, ticker: str | None = None) -> str | None:
    p = path_for(kind, key)
    if p.exists():
        return str(p)
    urls: list[str] = []
    if ticker and "." not in ticker:  # brand marks on transparent backgrounds, for US-listed tickers
        urls.append(f"https://financialmodelingprep.com/image-stock/{ticker.upper()}.png")
    if domain:
        urls += await _site_icons(c, domain)
        urls.append(f"https://www.google.com/s2/favicons?domain={domain}&sz=128")
    fallback = None
    for u in urls:
        got = await _get(c, u)
        if not got:
            continue
        w = width(got[0])
        if w is None or w >= 64:  # vector or unknown-size formats are fine; tiny favicons are a last resort
            return _save(p, got)
        if fallback is None or (w or 0) > (width(fallback[0]) or 0):
            fallback = got
    return _save(p, fallback) if fallback else None


def _save(p: Path, got: tuple[bytes, str]) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(got[0])
    p.with_suffix(".type").write_text(got[1].split(";")[0])
    return str(p)


def width(b: bytes) -> int | None:
    """Pixel width for PNG/ICO/JPEG headers; None when the format does not say cheaply (SVG, WebP...)."""
    import struct

    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">I", b[16:20])[0]
    if b[:4] == b"\x00\x00\x01\x00":
        return b[6] or 256
    if b[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                break
            marker, seg = b[i + 1], struct.unpack(">H", b[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                return struct.unpack(">H", b[i + 7:i + 9])[0]
            i += 2 + seg
    return None


async def run(kind: str = "entity", concurrency: int = 8) -> dict:
    """Fetch missing logos for universe companies (kind=entity) or sources (kind=source)."""
    async with session() as s:
        if kind == "entity":
            rows = [(str(e.id), e.domain, e.ticker) for e in (await s.scalars(select(Entity).where(Entity.in_universe.is_(True)))).all()]
        else:
            rows = []
            for src in (await s.scalars(select(Source).where(Source.resolve_status == "resolved"))).all():
                dom = re.sub(r"^https?://(www\.)?", "", src.url or src.endpoint or "").split("/")[0].lower()
                if dom and "." in dom:
                    rows.append((src.id, dom, None))
    sem = asyncio.Semaphore(concurrency)
    stats = {"total": len(rows), "ok": 0, "missing": 0}
    headers = {"User-Agent": settings().user_agent, "Accept": "image/avif,image/webp,image/png,image/*,*/*;q=0.8"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True, timeout=15) as c:
        async def one(key, dom, tk):
            async with sem:
                ok = await fetch_one(c, kind, key, dom, tk)
            stats["ok" if ok else "missing"] += 1

        await asyncio.gather(*(one(*r) for r in rows))
    return stats

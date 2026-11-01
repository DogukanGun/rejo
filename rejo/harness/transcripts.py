"""Podcast transcripts: the file a publisher links with <podcast:transcript> (VTT, SRT, the Podcasting 2.0 JSON, or
plain text/HTML) becomes a timed, speaker-attributed `transcript` item, extracted like any other source. Claims from it
carry speaker and start/end seconds, and are typed `attributed`: a transcript proves what was said, not that it is true.

YouTube: the Data API's captions.download needs edit rights on the video, so public captions are not fetched, and
pages are not scraped. Only publisher-provided transcripts are used; speech recognition is deferred."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from sqlalchemy import select, text

from rejo.db import Item, session
from rejo.fetchers.base import RawItem, html_to_text
from rejo.harness import documents, jobs

log = logging.getLogger("rejo.harness")
CUE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
VOICE = re.compile(r"^<v(?:\.[\w.]+)?\s+([^>]+)>")
SPEAKER = re.compile(r"^([A-Z][\w .'\-]{1,40}):\s+(.+)$")


@dataclass
class Segment:
    start: float | None
    end: float | None
    speaker: str | None
    text: str


def _secs(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse(raw: str, mime: str | None = None) -> list[Segment]:
    raw = raw.lstrip("﻿")
    if (mime or "").endswith("json") or raw.lstrip()[:1] in "{[":
        try:
            data = json.loads(raw)
            segs = data.get("segments", []) if isinstance(data, dict) else data
            return [Segment(float(x["startTime"]) if x.get("startTime") is not None else None,
                            float(x["endTime"]) if x.get("endTime") is not None else None,
                            x.get("speaker"), str(x.get("body", "")).strip()) for x in segs if x.get("body")]
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    if CUE.search(raw[:5000]):
        out: list[Segment] = []
        for block in re.split(r"\n\s*\n", raw.replace("\r", "")):
            m = CUE.search(block)
            if not m:
                continue
            body = block[m.end():].strip()
            body = re.sub(r"</?c[^>]*>|</v>", "", body)
            spk = None
            if v := VOICE.match(body):
                spk, body = v.group(1).strip(), body[v.end():]
            body = re.sub(r"<[^>]+>", "", body).replace("\n", " ").strip()
            if (sp := SPEAKER.match(body)) and not spk:
                spk, body = sp.group(1), sp.group(2)
            if body:
                out.append(Segment(_secs(*m.groups()[:4]), _secs(*m.groups()[4:]), spk, body))
        return _merge(out)
    plain = html_to_text(raw) if "<" in raw[:200] else raw
    out = []
    for line in [x.strip() for x in plain.splitlines() if x.strip()]:
        sp = SPEAKER.match(line)
        out.append(Segment(None, None, sp.group(1) if sp else None, sp.group(2) if sp else line))
    return out


def _merge(segs: list[Segment], max_chars: int = 600) -> list[Segment]:
    """Caption cues are a few words each: join consecutive cues by the same speaker into readable turns."""
    out: list[Segment] = []
    for s in segs:
        if out and out[-1].speaker == s.speaker and len(out[-1].text) + len(s.text) < max_chars:
            out[-1].text += " " + s.text
            out[-1].end = s.end
        else:
            out.append(Segment(s.start, s.end, s.speaker, s.text))
    return out


def _ts(x: float | None) -> str:
    if x is None:
        return ""
    x = int(x)
    return f"[{x // 3600:02d}:{x % 3600 // 60:02d}:{x % 60:02d}] "


def render(segs: list[Segment]) -> tuple[str, list[list]]:
    """Body text plus a compact map [[body_offset, start, end, speaker], ...] for locating quotes."""
    parts, index, off = [], [], 0
    for s in segs:
        line = f"{_ts(s.start)}{s.speaker + ': ' if s.speaker else ''}{s.text}"
        index.append([off, s.start, s.end, s.speaker])
        parts.append(line)
        off += len(line) + 1
    return "\n".join(parts), index


def locate_segment(meta: dict, body_offset: int) -> tuple[float | None, float | None, str | None]:
    best = None
    for off, start, end, spk in meta.get("segments") or []:
        if off <= body_offset:
            best = (start, end, spk)
        else:
            break
    return best or (None, None, None)


async def enqueue_new(limit: int = 50) -> int:
    """Episodes that link a transcript and have not been queued yet."""
    async with session() as s:
        ids = (await s.execute(text(
            "SELECT i.id FROM items i WHERE i.kind = 'episode' AND i.meta ? 'transcript_url' "
            "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.key = 'transcript:' || i.id) "
            "ORDER BY i.published_at DESC LIMIT :n"), {"n": limit})).scalars().all()
    n = 0
    for i in ids:
        n += bool(await jobs.enqueue("fetch_transcript", f"transcript:{i}", {"item_id": i}, priority=5))
    return n


async def fetch_for(item_id: int) -> dict:
    from rejo.store.ingest import store_items

    async with session() as s:
        it = await s.get(Item, item_id)
    if it is None or not (url := (it.meta or {}).get("transcript_url")):
        return {"skipped": "no transcript"}
    doc = await documents.fetch(url)
    if doc.access != "ok" or not doc.text:
        return {"refused": doc.access}
    segs = parse(doc.text, doc.mime)
    if not segs:
        return {"skipped": "unparsed"}
    body, index = render(segs)
    async with session() as s:
        exists = await s.scalar(select(Item.id).where(Item.external_id == f"{it.external_id}#transcript"[:500],
                                                      Item.source_id == it.source_id))
    if exists:
        return {"exists": exists}
    n = await store_items(it.source_id, [RawItem(
        external_id=f"{it.external_id}#transcript", title=f"{it.title} (transcript)", url=url, published_at=it.published_at,
        body=body, author=it.author, kind="transcript",
        meta={"episode_item_id": it.id, "transcript_url": url, "segments": index, "timed": segs[0].start is not None})])
    return {"segments": len(segs), "stored": n}

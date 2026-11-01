"""Load the Dragonfly source tracker workbook into `sources`.

`All sources` is the canonical union (one row per source, with a stable
`source_id`). The channel tabs only add columns that tab alone carries: the X
tab's account fields and the podcast fetch list's RSS feed / episode filter.
Every row is kept, including off-stack and tier-X X accounts: tier and
relevance are scoring priors, not filters.

Re-running is idempotent: sheet fields are overwritten, resolution fields
(access_method, endpoint, resolve_status, ...) are left alone.

    uv run python -I -m rejo.sources.import_tracker data/input/dragonfly-source-tracker-signals.xlsx
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import warnings
from collections import Counter
from pathlib import Path
from typing import Any

import openpyxl
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Source, session

log = logging.getLogger(__name__)

_LAYER = re.compile(r"L[1-5]")
SHEET_FIELDS = ("name", "segment", "channel", "kind", "url", "layers", "tier", "relevant",
                "confidence", "status_sheet", "listed_in", "notes", "extra")


def _rows(ws) -> list[dict[str, Any]]:
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    out = []
    for raw in it:
        row = {h: (v.strip() if isinstance(v, str) else v) for h, v in zip(header, raw) if h}
        if any(v not in (None, "") for v in row.values()):
            out.append(row)
    return out


def _layers(raw: Any) -> list[str]:
    """'L1, L3' / 'L1-L5' / 'L3-L5' -> sorted list of layer codes."""
    if not raw:
        return []
    text = str(raw)
    found: set[str] = set()
    for a, b in re.findall(r"L([1-5])\s*[-–]\s*L([1-5])", text):
        found.update(f"L{i}" for i in range(int(a), int(b) + 1))
    found.update(_LAYER.findall(text))
    return sorted(found)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def read_workbook(path: Path) -> list[dict[str, Any]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)

    x_rows = {r["source_id"]: r for r in _rows(wb["X"]) if r.get("source_id")}
    pods = {str(r["Show"]).lower(): r for r in _rows(wb["Podcast fetch list"]) if r.get("Show")}

    records: dict[str, dict[str, Any]] = {}
    for r in _rows(wb["All sources"]):
        name = r.get("Source") or ""
        sid = r.get("source_id") or f"{_slug(r.get('Channel') or 'misc')}:{_slug(name)}"
        if not name:
            continue
        rec: dict[str, Any] = {
            "id": sid[:64],
            "name": name,
            "segment": r.get("Segment"),
            "channel": r.get("Channel") or "Unknown",
            "kind": r.get("Kind"),
            "url": r.get("URL"),
            "layers": _layers(r.get("AI layers")),
            "tier": r.get("Tier"),
            "relevant": None,
            "confidence": None,
            "status_sheet": r.get("Status"),
            "listed_in": r.get("Listed in"),
            "notes": r.get("Notes"),
            "extra": {k: r[k] for k in ("Also on",) if r.get(k)},
        }
        if (x := x_rows.get(sid)) is not None:
            rec["relevant"] = x.get("Relevant (non-person)")
            rec["confidence"] = x.get("Confidence")
            rec["extra"].update({
                "handle": (x.get("Handle") or "").lstrip("@"),
                "account_type": x.get("Account type"),
                "layer_name": x.get("Layer name"),
                "x_list_category": x.get("X-list category"),
                "followed": x.get("Followed"),
            })
            if x.get("AI layer") and not rec["layers"]:
                rec["layers"] = _layers(x.get("AI layer"))
            rec["extra"]["off_stack"] = x.get("AI layer") in ("Off-stack",)
            rec["extra"]["cross_layer"] = x.get("AI layer") == "Cross-layer"
        if rec["channel"] == "Podcasts" and (p := pods.get(name.lower())) is not None:
            rec["extra"].update({
                "rss": p.get("RSS feed"),
                "fetch_flag": p.get("Fetch"),
                "episode_filter": p.get("Episode filter (regex, optional)"),
                "apple_id": str(p.get("Apple ID") or "") or None,
                "feed_gives": p.get("What the feed gives"),
            })
        records[rec["id"]] = rec

    # Rows a channel tab carries that All sources lacks (e.g. Filings & IR "Quatry").
    for tab in wb.sheetnames:
        if tab in ("README", "Channels", "All sources", "X", "Podcast fetch list"):
            continue
        for r in _rows(wb[tab]):
            name = r.get("Source")
            if not name:
                continue
            sid = (r.get("source_id") or f"{_slug(tab)}:{_slug(name)}")[:64]
            if sid in records:
                continue
            if name == "Quatry":  # sheet typo; the hyperlink points at the Quartr API
                name = "Quartr API"
            records[sid] = {
                "id": sid, "name": name, "segment": None, "channel": r.get("Channel") or tab, "kind": r.get("Kind"),
                "url": r.get("URL"), "layers": _layers(r.get("AI layers (L1-L5)")), "tier": r.get("Tier"),
                "relevant": None, "confidence": None, "status_sheet": r.get("Status") or "Registered",
                "listed_in": r.get("Listed in") or f"tab:{tab}", "notes": r.get("Notes"), "extra": {},
            }
            log.info("added %s from tab %s (not in All sources)", sid, tab)

    # Podcast fetch-list shows that have no row in All sources.
    known = {r["name"].lower() for r in records.values() if r["channel"] == "Podcasts"}
    for show, p in pods.items():
        if show not in known:
            sid = f"podcast:{_slug(show)}"
            records[sid] = {
                "id": sid, "name": p["Show"], "segment": "Audio", "channel": "Podcasts", "kind": "channel_account",
                "url": None, "layers": [], "tier": None, "relevant": None, "confidence": None,
                "status_sheet": "Registered", "listed_in": "Podcast fetch list", "notes": p.get("Notes"),
                "extra": {"rss": p.get("RSS feed"), "fetch_flag": p.get("Fetch"),
                          "episode_filter": p.get("Episode filter (regex, optional)"),
                          "apple_id": str(p.get("Apple ID") or "") or None},
            }
    return list(records.values())


async def upsert(records: list[dict[str, Any]]) -> int:
    async with session() as s:
        for i in range(0, len(records), 200):
            chunk = records[i : i + 200]
            stmt = insert(Source).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[Source.id], set_={f: getattr(stmt.excluded, f) for f in SHEET_FIELDS}
            )
            await s.execute(stmt)
        await s.commit()
    return len(records)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx", type=Path)
    args = ap.parse_args()
    records = read_workbook(args.xlsx)
    n = asyncio.run(upsert(records))
    by_channel = Counter(r["channel"] for r in records)
    log.info("imported %s sources: %s", n, dict(by_channel.most_common()))


if __name__ == "__main__":
    main()

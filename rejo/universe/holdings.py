"""Add the companies that prospect funds hold (marketing/prospects/holdings/*.json) to the coverage universe.

A holding is matched to an existing company first by ticker, then by any known name, so a fund's "2330.TW" maps onto
the TSMC rejo already covers as "TSM" instead of creating a second TSMC. Only companies rejo does not know yet are created.
Each company is tagged meta.held_by (the funds) and the index "Prospect holdings"; enrichment (sector, industry, market
cap, website), logos and prices then fill in the rest, and supply research reaches them under its normal daily budget."""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import select

from rejo.db import Entity, EntityAlias, session
from rejo.evidence.entities import normalise
from rejo.universe.build import clean_name, upsert

INDEX = "Prospect holdings"
SUFFIX_COUNTRY = {
    "L": "United Kingdom", "DE": "Germany", "F": "Germany", "PA": "France", "AS": "Netherlands", "BR": "Belgium",
    "SW": "Switzerland", "ST": "Sweden", "CO": "Denmark", "OL": "Norway", "HE": "Finland", "MC": "Spain", "MI": "Italy",
    "LS": "Portugal", "WA": "Poland", "VI": "Austria", "IR": "Ireland", "T": "Japan", "TW": "Taiwan", "KS": "South Korea",
    "HK": "Hong Kong", "SS": "China", "SZ": "China", "NS": "India", "TO": "Canada", "AX": "Australia", "SA": "Brazil",
}
SECTORS = {"Information Technology", "Health Care", "Financials", "Consumer Discretionary", "Communication Services",
           "Industrials", "Consumer Staples", "Energy", "Utilities", "Real Estate", "Materials"}


_LEGAL = re.compile(r"\b(inc|corp|corporation|plc|ag|sa|se|nv|holding|holdings|group|ltd|limited|co|company|the|asa|ab|oyj|spa|class [abc])\b")


def name_key(n: str) -> str:
    """Company name without legal suffixes and punctuation: "Schneider Electric SE" == "Schneider Electric"."""
    return re.sub(r"[^a-z0-9]", "", _LEGAL.sub("", (n or "").lower()))


def load(folder: Path) -> list[dict]:
    """Holdings from all region files, merged by ticker, with the funds that hold each one."""
    by: dict[str, dict] = {}
    for f in sorted(folder.glob("*.json")):
        for firm in json.loads(f.read_text()):
            for h in firm.get("holdings") or []:
                tk = (h.get("ticker") or "").strip().upper()
                name = (h.get("name") or "").strip()
                if not tk or not name or " " in tk:
                    continue
                r = by.setdefault(tk, {"ticker": tk, "name": name, "sector": h.get("sector"), "held_by": set()})
                r["held_by"].add(firm["firm"])
                if not r.get("sector") and h.get("sector"):
                    r["sector"] = h["sector"]
    return list(by.values())


async def add(folder: str | Path = "marketing/prospects/holdings", dry: bool = False) -> dict:
    rows = load(Path(folder))
    stats = {"holdings": len(rows), "existing": 0, "new": 0}
    new: list[dict] = []
    async with session() as s:
        alias = dict((await s.execute(select(EntityAlias.alias, EntityAlias.entity_id))).all())
        listed = (await s.scalars(select(Entity).where(Entity.ticker.is_not(None)))).all()
        by_ticker = {e.ticker.upper(): e for e in listed}
        by_key: dict[str, list[Entity]] = {}
        for e in listed:   # the same company under another listing (ADR vs home market): match on the bare name
            by_key.setdefault(name_key(e.name), []).append(e)
        for r in rows:
            # Exact ticker only: "SU.PA" (Schneider) must not match "SU" (Suncor). Other listings match by name below.
            e = by_ticker.get(r["ticker"])
            if e is None:
                eid = next((alias[a] for a in (r["name"].lower(), normalise(r["name"]), clean_name(r["name"]).lower(),
                                               normalise(clean_name(r["name"]))) if a and len(a) >= 4 and a in alias), None)
                # (a 2-3 letter name like "SK" is shared by several companies: never match on it)
                e = await s.get(Entity, eid) if eid else None
                if e is not None and not (e.ticker or e.in_universe):
                    e = None   # an unlisted mention with the same name: let the upsert fold it into the new listed company
                if e is None and len(cands := by_key.get(name_key(r["name"]), [])) == 1 and len(name_key(r["name"])) >= 3:
                    e = cands[0]
            if e is not None:
                stats["existing"] += 1
                meta = dict(e.meta or {})
                meta["held_by"] = sorted(set(meta.get("held_by", [])) | r["held_by"])
                meta["indices"] = sorted(set(meta.get("indices", [])) | {INDEX})
                e.meta = meta
                e.in_universe = True if e.ticker else e.in_universe
                continue
            suffix = r["ticker"].rsplit(".", 1)[1] if "." in r["ticker"] else ""
            new.append({"ticker": r["ticker"], "name": r["name"], "sector": r["sector"] if r["sector"] in SECTORS else None,
                        "sub_industry": None, "cik": None, "country": SUFFIX_COUNTRY.get(suffix, "United States" if not suffix else None),
                        "indices": [INDEX], "aliases": [], "held_by": sorted(r["held_by"])})
        if not dry:
            await s.commit()
    stats["new"] = len(new)
    if dry or not new:
        stats["sample_new"] = [n["ticker"] for n in new[:20]]
        return stats
    stats["upsert"] = await upsert(new)
    async with session() as s:   # remember who holds the new ones too
        for n in new:
            e = await s.scalar(select(Entity).where(Entity.ticker == n["ticker"]))
            if e is not None:
                e.meta = {**(e.meta or {}), "held_by": n["held_by"]}
        await s.commit()
    return stats

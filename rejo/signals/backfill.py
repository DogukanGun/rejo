"""History from the SEC's quarterly Insider Transactions data sets: officers, and the trades the baselines need.

    uv run python -m rejo.signals backfill --quarters 8

Only the professional columns are read; the files' address and ownership-note columns are never touched."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import zipfile
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import InsiderTrade, SignalFiling, session
from rejo.fetchers.base import get, http_client
from rejo.signals import edgar, parse, publish, rules

log = logging.getLogger("rejo.signals")
PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
csv.field_size_limit(10_000_000)


def _rows(z: zipfile.ZipFile, name: str):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)


def read(raw: bytes, ciks: set[int]) -> dict[str, dict]:
    """accession -> {cik, filed, ownership}: one quarter's filings about our companies."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    out: dict[str, dict] = {}
    for r in _rows(z, "SUBMISSION.tsv"):
        cik, filed = r["ISSUERCIK"].lstrip("0"), parse.day_any(r["FILING_DATE"])
        if cik.isdigit() and int(cik) in ciks and filed:
            out[r["ACCESSION_NUMBER"]] = {"cik": int(cik), "filed": filed, "remarks": r.get("REMARKS") or "", "o": parse.Ownership(
                form=r["DOCUMENT_TYPE"], issuer_cik=int(cik), owners=[], plan_10b5_1=(r.get("AFF10B5ONE") or "").strip().lower() in ("1", "true"),
                original=parse.day_any(r.get("DATE_OF_ORIG_SUB") or ""))}
    for r in _rows(z, "REPORTINGOWNER.tsv"):
        x = out.get(r["ACCESSION_NUMBER"])
        if x is None:
            continue
        rel = r["RPTOWNER_RELATIONSHIP"].lower()
        officer, director = "officer" in rel, "director" in rel
        role = (r["RPTOWNER_TITLE"] if officer else "") or ("Director" if director else "10% owner" if "ten" in rel else "")
        role = parse.role_of(role, x["remarks"])
        x["o"].owners.append(parse.Owner(r["RPTOWNERCIK"].lstrip("0"), parse.display_name(r["RPTOWNERNAME"]), role[:120], officer, director))
    held: dict[str, dict[tuple, float]] = defaultdict(dict)
    for name in ("NONDERIV_HOLDING.tsv", "NONDERIV_TRANS.tsv"):
        rows = [r for r in _rows(z, name) if r["ACCESSION_NUMBER"] in out]
        if name.startswith("NONDERIV_T"):
            rows.sort(key=lambda r: (r["ACCESSION_NUMBER"], int(r["NONDERIV_TRANS_SK"])))
        for i, r in enumerate(rows):
            acc = r["ACCESSION_NUMBER"]
            after = parse._num(r["SHRS_OWND_FOLWNG_TRANS"])
            if after is not None:
                held[acc][(r["SECURITY_TITLE"].lower(), r["DIRECT_INDIRECT_OWNERSHIP"], r["NATURE_OF_OWNERSHIP"].lower())] = after
            if not name.startswith("NONDERIV_T"):
                continue
            day, shares = parse.day_any(r["TRANS_DATE"]), parse._num(r["TRANS_SHARES"])
            if day and shares and r["TRANS_CODE"]:
                o = out[acc]["o"]
                o.trades.append(parse.Trade(line=len(o.trades), day=day, code=r["TRANS_CODE"], shares=shares,
                                            acquired=r["TRANS_ACQUIRED_DISP_CD"] == "A", price=parse._num(r["TRANS_PRICEPERSHARE"])))
    for name in ("DERIV_HOLDING.tsv", "DERIV_TRANS.tsv"):
        for r in _rows(z, name):
            if r["ACCESSION_NUMBER"] in out and parse.convertible(r["SECURITY_TITLE"]):
                after = parse._num(r["SHRS_OWND_FOLWNG_TRANS"])
                if after is not None:
                    held[r["ACCESSION_NUMBER"]][(r["SECURITY_TITLE"].lower(), r["DIRECT_INDIRECT_OWNERSHIP"], r["NATURE_OF_OWNERSHIP"].lower())] = after
    for acc, h in held.items():
        out[acc]["o"].held_after = sum(h.values())
    return out


async def run(quarters: int = 8, only: list[str] | None = None) -> dict:
    cos = {c.cik: c for c in await edgar.companies(only)}
    h = {"User-Agent": settings().sec_user_agent}
    n_filings = n_trades = 0
    async with http_client() as client:
        page = (await get(client, PAGE, headers=h)).text
        links = sorted({m for m in re.findall(r'href="([^"]+?\d{4}q[1-4]_form345\.zip)"', page)},
                       key=lambda u: re.search(r"(\d{4}q\d)", u).group(1))[-quarters:]
        for link in links:     # oldest first, so amendments find what they amend
            data = await asyncio.to_thread(read, (await get(client, f"https://www.sec.gov{link}", headers=h, timeout=120)).content, set(cos))
            async with session() as s:
                have = set((await s.scalars(select(InsiderTrade.accession).where(InsiderTrade.accession.in_(list(data))))).all()) if data else set()
                for acc, x in sorted(data.items(), key=lambda kv: (kv[1]["filed"], kv[0])):
                    if acc in have or not x["o"].owners:
                        continue
                    c = cos[x["cik"]]
                    url = f"https://www.sec.gov/Archives/edgar/data/{c.cik}/{acc.replace('-', '')}/{acc}-index.htm"
                    n_trades += await edgar.store_ownership(s, c.entity_id, x["o"], acc, x["filed"], url)
                    await s.execute(insert(SignalFiling).values(accession=acc, entity_id=c.entity_id, form=x["o"].form, filed=x["filed"],
                                                                status="backfill").on_conflict_do_nothing())
                    n_filings += 1
                await s.commit()
            log.info("backfill %s: %s filings", link.rsplit("/", 1)[-1], len(data))
    found: list[rules.Signal] = []
    for c in cos.values():
        async with session() as s:
            found += rules.insider_signals(c.entity_id, c.name, await edgar.trades_of(s, c.entity_id, date(2000, 1, 1)))
    new = await publish.store(found)
    return {"quarters": len(links), "filings": n_filings, "trades": n_trades, "signals": len(new)}

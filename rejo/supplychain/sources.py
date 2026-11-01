"""Documents behind supply-chain research: fetch any URL as text (HTML or PDF), pull the supply-relevant parts of the
latest annual report from EDGAR, and parse supplier-list documents into rows without a model."""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass

import httpx

from rejo.config import settings

log = logging.getLogger("rejo.supplychain")
_cache: dict[str, str | None] = {}


async def fetch_text(client: httpx.AsyncClient, url: str) -> str | None:
    """A page or PDF as plain text; None if unreachable or if the site refuses automated reading (robots.txt, a bot
    wall, a paywall). Refusals are respected, never retried around. Kept in the shared document cache (rejo/harness)."""
    from rejo.harness import documents

    if url in _cache:
        return _cache[url]
    try:
        doc = await documents.fetch(url)
        text = doc.text if doc.access == "ok" else None
    except Exception as exc:  # unreachable, TLS, timeouts: the relation simply stays unverified
        log.info("fetch %s: %s", url, exc)
        text = None
    if len(_cache) > 2000:
        _cache.clear()
    _cache[url] = text
    return text


def _pdf_text(data: bytes) -> str | None:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:120])
    except Exception as exc:
        log.info("pdf parse: %s", exc)
        return None


# --------------------------------------------------------------------------- annual report
SECTION = re.compile(r"(raw materials|suppliers?|sourcing|manufactur\w+|co-?packers?|bottl\w+|customers?|"
                     r"concentration|distribut\w+|contract manufactur\w+|purchase commitments?)", re.I)


async def annual_report(client: httpx.AsyncClient, cik: str | int | None) -> dict | None:
    """Latest 10-K/20-F: url and the paragraphs that talk about suppliers, raw materials and customers."""
    if not cik:
        return None
    h = {"User-Agent": settings().sec_user_agent}
    try:
        r = await client.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=h, timeout=30)
        r.raise_for_status()
        rec = r.json().get("filings", {}).get("recent", {})
    except Exception as exc:
        log.info("submissions %s: %s", cik, exc)
        return None
    for i, form in enumerate(rec.get("form", [])):
        if form in ("10-K", "20-F", "40-F"):
            acc = rec["accessionNumber"][i].replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{rec['primaryDocument'][i]}"
            text = await fetch_text(client, url)
            if not text:
                return None
            paras = [p.strip() for p in re.split(r"\n{1,}", text) if 120 < len(p.strip()) < 3000]
            keep = [p for p in paras if len(SECTION.findall(p)) >= 2][:60]
            return {"url": url, "form": form, "filed": rec["filingDate"][i], "excerpt": "\n\n".join(keep)[:24000]}
    return None


# --------------------------------------------------------------------------- supplier lists
@dataclass
class ListRow:
    name: str
    country: str | None = None
    parent: str | None = None
    detail: str | None = None


_COUNTRIES = ("Indonesia", "Malaysia", "Brazil", "Mexico", "United States", "USA", "Canada", "Ghana", "Côte d'Ivoire",
              "Ivory Coast", "Ecuador", "Nigeria", "Cameroon", "Colombia", "Guatemala", "Honduras", "Thailand", "Vietnam",
              "China", "India", "Philippines", "Papua New Guinea", "Peru", "Germany", "Netherlands", "Belgium", "France",
              "Italy", "Spain", "United Kingdom", "UK", "Poland", "Turkey", "Japan", "Korea", "Taiwan", "Argentina",
              "Chile", "South Africa", "Australia", "New Zealand", "Switzerland", "Ireland", "Sweden", "Finland")
_CO = re.compile(r"\b(inc|corp|corporation|co|company|ltd|limited|llc|plc|gmbh|ag|sa|s\.a\.|nv|bv|pt|tbk|sdn bhd|bhd|"
                 r"group|holdings?|industries|mills?|cooperative|coop|packaging|foods?|ingredients|chemicals?|"
                 r"products|international|enterprises?|trading|plantations?|oil|refinery|sugar|dairy)\b\.?", re.I)


def parse_list(text: str, limit: int = 2000) -> list[ListRow]:
    """Rows of a supplier-list document (one supplier per line or table row). Code only: keeps lines that look like a
    company name, with a country and a parent group when the line has them."""
    rows, seen = [], set()
    for raw in text.splitlines():
        line = re.sub(r"\s{2,}", " | ", raw.strip())
        if not (4 <= len(line) <= 220) or not _CO.search(line):
            continue
        if re.search(r"\b(page|copyright|©|www\.|http|table of contents|disclaimer|this list|we source)\b", line, re.I):
            continue
        parts = [p.strip(" ,;") for p in re.split(r"\s\|\s|\t|;", line) if p.strip(" ,;")]
        name = next((p for p in parts if _CO.search(p) and not p.replace(".", "").isdigit()), parts[0])
        name = re.sub(r"^\d+[\.\)]?\s*", "", name)[:120]
        country = next((c for c in _COUNTRIES if re.search(rf"\b{re.escape(c)}\b", line)), None)
        parent = next((p for p in parts if p != name and _CO.search(p) and len(p) < 80), None)
        key = name.lower()
        if len(name) < 4 or key in seen:
            continue
        seen.add(key)
        rows.append(ListRow(name=name, country=country, parent=parent, detail=line[:220]))
        if len(rows) >= limit:
            break
    return rows

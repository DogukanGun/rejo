"""Lazy prices (Cohen, Malloy & Nguyen 2020): changes in 10-K/10-Q language are informative and slowly priced.

For each tracked ticker: take the two latest filings of the same form (10-K vs 10-K, 10-Q vs 10-Q), extract the
Risk Factors section, split into sentences, and compare. Similarity = Jaccard over normalised sentence sets.
Added sentences become a filing_diff item with deterministic claims (verbatim quotes), which then flow through
truth -> score -> beliefs -> ripples -> brief like any other evidence.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.config import settings
from rejo.db import Claim, Entity, FilingDiff, Item, Source, session
from rejo.fetchers.base import content_hash, html_to_text, http_client, parse_date

log = logging.getLogger(__name__)
SOURCE_ID = "rejo:filing-diff"
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")
_START = re.compile(r"item\s*1a\.?\s*[\-–—:]?\s*risk\s+factors", re.I)
_END = re.compile(r"item\s*(1b|2|3|4|5)\.?\s*[\-–—:]?\s*(unresolved|properties|legal|unregistered|mine|quantitative|defaults|other)", re.I)
RISKY = re.compile(r"\b(could|may|might|risk|adverse|uncertain|depend|shortage|constrain|export|tariff|litigation|"
                   r"supply|capacity|customer concentration|impair|decline|competition|regulat)\w*", re.I)


def risk_section(text: str) -> str:
    starts = [m.end() for m in _START.finditer(text)]
    if not starts:
        return ""
    # The table of contents mentions Item 1A first; the real section is the longest span.
    best = ""
    for st in starts:
        m = _END.search(text, st)
        seg = text[st: m.start() if m else st + 400_000]
        if len(seg) > len(best):
            best = seg
    return best


def sentences(section: str) -> list[str]:
    out = []
    for s in _SENT.split(re.sub(r"\s+", " ", section)):
        s = s.strip()
        if 60 <= len(s) <= 2500:
            out.append(s)
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\d", "#", s.lower()))


def _words(s: str) -> frozenset:
    return frozenset(w for w in _norm(s).split() if len(w) > 2)


def diff(old: list[str], new: list[str], keep: float = 0.72) -> tuple[float, list[str], list[str]]:
    """Fuzzy sentence alignment: a sentence survives if some sentence on the other side shares >= `keep` of its
    words (Jaccard). Similarity = share of sentences that survived, both directions (Lazy Prices-style)."""
    wo, wn = [_words(x) for x in old], [_words(x) for x in new]

    def matched(w, pool) -> bool:
        return any(w and p and len(w & p) / len(w | p) >= keep for p in pool)

    added = [x for x, w in zip(new, wn) if not matched(w, wo)]
    removed = [x for x, w in zip(old, wo) if not matched(w, wn)]
    total = len(old) + len(new)
    sim = (total - len(added) - len(removed)) / max(1, total)
    return round(sim, 4), added, removed


async def _filings(client: httpx.AsyncClient, cik: str, forms=("10-K", "10-Q")) -> list[dict]:
    h = {"User-Agent": settings().sec_user_agent}
    r = await client.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=h)
    r.raise_for_status()
    rec = r.json().get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(rec.get("form", [])):
        if form in forms:
            acc = rec["accessionNumber"][i]
            out.append({"form": form, "accession": acc, "filed": rec["filingDate"][i],
                        "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{rec['primaryDocument'][i]}"})
    return out


async def _section(client: httpx.AsyncClient, url: str) -> str:
    r = await client.get(url, headers={"User-Agent": settings().sec_user_agent})
    r.raise_for_status()
    await asyncio.sleep(0.2)
    return risk_section(html_to_text(r.text))


async def _ensure_source(s) -> None:
    if not await s.get(Source, SOURCE_ID):
        s.add(Source(id=SOURCE_ID, name="SEC filing diff (rejo)", channel="Filings & IR", kind="derived", tier="A",
                     resolve_status="resolved", access_method="derived", layers=[]))
        await s.flush()


async def run(tickers: list[str], max_claims: int = 6) -> list[dict]:
    from rejo.sources.resolve import Resolver

    results = []
    async with http_client() as client:
        ciks = await Resolver(client).sec_ciks(tickers)
        for tk, cik in ciks.items():
            try:
                fl = await _filings(client, cik)
            except httpx.HTTPError as exc:
                log.warning("filings %s: %s", tk, exc)
                continue
            for form in ("10-K", "10-Q"):
                same = [f for f in fl if f["form"] == form][:2]
                if len(same) < 2:
                    continue
                new, old = same
                async with session() as s:
                    if await s.scalar(select(FilingDiff.id).where(FilingDiff.accession == new["accession"], FilingDiff.section == "risk_factors")):
                        continue
                try:
                    s_new, s_old = await _section(client, new["url"]), await _section(client, old["url"])
                except httpx.HTTPError as exc:
                    log.warning("filing doc %s: %s", tk, exc)
                    continue
                if not s_new or not s_old:
                    continue
                so, sn = sentences(s_old), sentences(s_new)
                sim, added, removed = diff(so, sn)
                # Implausible diffs are extraction failures (layout change, TOC captured), not findings: refuse them.
                if len(so) < 15 or len(sn) < 15 or sim < 0.15:
                    log.info("filing diff %s %s skipped: extraction unreliable (sentences %s/%s, sim %.2f)", tk, form, len(so), len(sn), sim)
                    results.append({"ticker": tk, "form": form, "skipped": "section extraction unreliable"})
                    continue
                results.append(await _store(tk, form, new, old, sim, added, removed, max_claims))
    return results


async def _store(tk: str, form: str, new: dict, old: dict, sim: float, added: list[str], removed: list[str], max_claims: int) -> dict:
    added_risky = sorted(added, key=lambda x: -len(RISKY.findall(x)))[:40]
    async with session() as s:
        await _ensure_source(s)
        eid = await s.scalar(select(Entity.id).where(Entity.ticker == tk))
        body = "\n".join(added_risky) or "(no new sentences)"
        title = f"{tk} {form} risk factors changed vs prior {form} (similarity {sim:.0%}): {len(added)} new, {len(removed)} removed sentences"
        filed = parse_date(new["filed"]) or datetime.now(timezone.utc)
        res = await s.execute(insert(Item).values(
            content_hash=content_hash(title, new["url"], body), source_id=SOURCE_ID, external_id=new["accession"], kind="filing_diff",
            title=title, body=body, url=new["url"], published_at=filed,
            meta={"ticker": tk, "form": form, "similarity": sim, "prev": old["accession"]}, extract_status="done",
        ).on_conflict_do_nothing(index_elements=[Item.content_hash]).returning(Item.id))
        item_id = res.scalar()
        await s.execute(insert(FilingDiff).values(
            ticker=tk, section="risk_factors", form=form, accession=new["accession"], prev_accession=old["accession"],
            filed=filed.date(), prev_filed=(parse_date(old["filed"]) or filed).date(), similarity=sim,
            added=added_risky, removed=removed[:40], item_id=item_id).on_conflict_do_nothing(constraint="uq_filing_diff"))
        text_full = f"{title}\n\n{body}"
        n = 0
        if item_id and eid:
            for sent in added_risky[:max_claims]:
                start = text_full.find(sent)
                s.add(Claim(item_id=item_id, source_id=SOURCE_ID, text=f"New {form} risk-factor language at {tk}: {sent[:300]}",
                            quote=sent, quote_start=max(0, start), entities=[tk], entity_ids=[eid], metric_key="risk_factor_change",
                            as_of=filed.date(), evidence_class="signal", layers=[], valid_from=filed.date()))
                n += 1
        await s.commit()
    if item_id:
        from rejo import events

        await events.publish("item.new", source_id=SOURCE_ID, item_ids=[item_id])
    return {"ticker": tk, "form": form, "similarity": sim, "added": len(added), "removed": len(removed), "claims": n}

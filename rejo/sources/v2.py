"""Source list v2: the whole covered market, not only the AI stack.

    uv run python -m rejo.sources.v2            # write data/input/rejo-sources-v2.csv and upsert the rows (unresolved)

Groups:
  company news      one Google News query per universe company; non-US companies in their home language and edition
  filings           SEC EDGAR per GICS sector (8-K with documents, 10-Q, 10-K, 6-K, 20-F)
  trade press       6-10 specialist outlets per sector (homepages; the resolver discovers the feed)
  regulators        FDA, SEC, FTC, DOJ, FERC, FCC, EPA, CFPB, OCC, CMS, ...
  macro             Fed, BLS, BEA, Treasury, EIA, ECB, BoE, BoJ, IMF, OPEC
Each row carries its spec in `extra.spec`; nothing is fetched until the resolver has probed it.
"""

from __future__ import annotations

import asyncio
import csv
import re
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Entity, Source, session
from rejo.universe.local import edition

OUT = Path("data/input/rejo-sources-v2.csv")
SIGNAL = "(earnings OR revenue OR guidance OR outlook OR acquisition OR deal OR contract OR approval OR FDA OR lawsuit OR " \
         "recall OR downgrade OR upgrade OR layoffs OR CEO OR dividend OR buyback)"

TRADE_PRESS: dict[str, list[tuple[str, str]]] = {
    "Health Care": [("STAT", "https://www.statnews.com"), ("Fierce Biotech", "https://www.fiercebiotech.com"),
                    ("Fierce Pharma", "https://www.fiercepharma.com"), ("Endpoints News", "https://endpts.com"),
                    ("BioPharma Dive", "https://www.biopharmadive.com"), ("MedTech Dive", "https://www.medtechdive.com"),
                    ("Healthcare Dive", "https://www.healthcaredive.com"), ("Fierce Healthcare", "https://www.fiercehealthcare.com")],
    "Financials": [("American Banker", "https://www.americanbanker.com"), ("Banking Dive", "https://www.bankingdive.com"),
                   ("Payments Dive", "https://www.paymentsdive.com"), ("Insurance Journal", "https://www.insurancejournal.com"),
                   ("Finextra", "https://www.finextra.com"), ("Pensions & Investments", "https://www.pionline.com"),
                   ("The Block", "https://www.theblock.co")],
    "Energy": [("Rigzone", "https://www.rigzone.com"), ("OilPrice", "https://oilprice.com"), ("World Oil", "https://www.worldoil.com"),
               ("Hart Energy", "https://www.hartenergy.com"), ("Offshore Energy", "https://www.offshore-energy.biz"),
               ("Natural Gas Intelligence", "https://www.naturalgasintel.com")],
    "Utilities": [("Utility Dive", "https://www.utilitydive.com"), ("Canary Media", "https://www.canarymedia.com"),
                  ("POWER Magazine", "https://www.powermag.com"), ("T&D World", "https://www.tdworld.com"),
                  ("Energy-Storage.news", "https://www.energy-storage.news")],
    "Industrials": [("FreightWaves", "https://www.freightwaves.com"), ("Supply Chain Dive", "https://www.supplychaindive.com"),
                    ("Aviation Week", "https://aviationweek.com"), ("Defense News", "https://www.defensenews.com"),
                    ("Breaking Defense", "https://breakingdefense.com"), ("Construction Dive", "https://www.constructiondive.com"),
                    ("Manufacturing Dive", "https://www.manufacturingdive.com"), ("Railway Age", "https://www.railwayage.com"),
                    ("Simple Flying", "https://simpleflying.com")],
    "Consumer Discretionary": [("Retail Dive", "https://www.retaildive.com"), ("Modern Retail", "https://www.modernretail.co"),
                               ("Electrek", "https://electrek.co"), ("InsideEVs", "https://insideevs.com"), ("Skift", "https://skift.com"),
                               ("Restaurant Business", "https://www.restaurantbusinessonline.com"),
                               ("The Business of Fashion", "https://www.businessoffashion.com")],
    "Consumer Staples": [("Food Dive", "https://www.fooddive.com"), ("Grocery Dive", "https://www.grocerydive.com"),
                         ("FoodNavigator-USA", "https://www.foodnavigator-usa.com"), ("Just Drinks", "https://www.just-drinks.com"),
                         ("CosmeticsDesign", "https://www.cosmeticsdesign.com"), ("Supermarket News", "https://www.supermarketnews.com")],
    "Materials": [("MINING.COM", "https://www.mining.com"), ("C&EN", "https://cen.acs.org"), ("Kitco News", "https://www.kitco.com/news"),
                  ("MetalMiner", "https://agmetalminer.com"), ("Packaging Dive", "https://www.packagingdive.com")],
    "Real Estate": [("Commercial Observer", "https://commercialobserver.com"), ("Bisnow", "https://www.bisnow.com"),
                    ("GlobeSt", "https://www.globest.com"), ("The Real Deal", "https://therealdeal.com"),
                    ("Multi-Housing News", "https://www.multihousingnews.com")],
    "Communication Services": [("Deadline", "https://deadline.com"), ("Variety", "https://variety.com"),
                               ("The Hollywood Reporter", "https://www.hollywoodreporter.com"), ("Light Reading", "https://www.lightreading.com"),
                               ("Fierce Network", "https://www.fierce-network.com"), ("Digiday", "https://digiday.com"),
                               ("GamesIndustry.biz", "https://www.gamesindustry.biz")],
    "Information Technology": [("The Register", "https://www.theregister.com"), ("CRN", "https://www.crn.com"),
                               ("EE Times", "https://www.eetimes.com"), ("SiliconANGLE", "https://siliconangle.com"),
                               ("CIO Dive", "https://www.ciodive.com"), ("Cybersecurity Dive", "https://www.cybersecuritydive.com")],
    "Markets": [("CNBC Top News", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
                ("MarketWatch Top Stories", "https://feeds.marketwatch.com/marketwatch/topstories/"),
                ("AP Business", "https://apnews.com/hub/business"), ("Calculated Risk", "https://www.calculatedriskblog.com"),
                ("Wolf Street", "https://wolfstreet.com"), ("Axios Markets", "https://www.axios.com/markets")],
}

REGULATORS: list[tuple[str, str, str | None]] = [  # (name, url, sector)
    ("FDA press releases", "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml", "Health Care"),
    ("FDA drug approvals and safety", "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/drugs/rss.xml", "Health Care"),
    ("FDA medical devices", "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/medical-devices/rss.xml", "Health Care"),
    ("CMS newsroom", "https://www.cms.gov/newsroom", "Health Care"),
    ("SEC press releases", "https://www.sec.gov/news/pressreleases.rss", "Financials"),
    ("FTC press releases", "https://www.ftc.gov/news-events/news/press-releases", None),
    ("DOJ news", "https://www.justice.gov/news", None),
    ("CFPB newsroom", "https://www.consumerfinance.gov/about-us/newsroom/", "Financials"),
    ("OCC news", "https://www.occ.gov/news-issuances/news-releases/index-news-releases.html", "Financials"),
    ("FDIC press releases", "https://www.fdic.gov/news/press-releases", "Financials"),
    ("FERC news", "https://www.ferc.gov/news-events/news", "Utilities"),
    ("FCC headlines", "https://www.fcc.gov/news-events/headlines", "Communication Services"),
    ("EPA news releases", "https://www.epa.gov/newsreleases", None),
    ("NHTSA recalls news", "https://www.nhtsa.gov/press-releases", "Consumer Discretionary"),
    ("FAA newsroom", "https://www.faa.gov/newsroom", "Industrials"),
    ("USTR press", "https://ustr.gov/about-us/policy-offices/press-office/press-releases", None),
    ("Commerce BIS press", "https://www.bis.gov/press-releases", "Information Technology"),
    ("European Commission competition", "https://ec.europa.eu/commission/presscorner/home/en", None),
]

MACRO: list[tuple[str, str]] = [
    ("Federal Reserve press releases", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Federal Reserve speeches", "https://www.federalreserve.gov/feeds/speeches.xml"),
    ("BLS latest releases", "https://www.bls.gov/feed/bls_latest.rss"),
    ("BEA releases", "https://apps.bea.gov/rss/rss.xml"),
    ("US Treasury press", "https://home.treasury.gov/news/press-releases"),
    ("EIA Today in Energy", "https://www.eia.gov/rss/todayinenergy.xml"),
    ("EIA press releases", "https://www.eia.gov/rss/press_rss.xml"),
    ("ECB press releases", "https://www.ecb.europa.eu/rss/press.html"),
    ("Bank of England news", "https://www.bankofengland.co.uk/rss/news"),
    ("Bank of Japan what's new", "https://www.boj.or.jp/en/rss/whatsnew.xml"),
    ("IMF news", "https://www.imf.org/en/News"),
    ("OPEC press", "https://www.opec.org/opec_web/en/press_room/28.htm"),
    ("Atlanta Fed GDPNow", "https://www.atlantafed.org/cqer/research/gdpnow"),
]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def gnews_target(q: str, ed: tuple[str, str, str] | None = None) -> dict:
    hl, gl, ceid = ed or ("en-US", "US", "US:en")
    return {"method": "rss", "endpoint": f"https://news.google.com/rss/search?hl={hl}&gl={gl}&ceid={ceid}&q={quote(q)}",
            "params": {"kind": "headline", **({"lang": hl} if ed else {})}}


def _row(sid, name, channel, url, sector=None, tier="B", kind="news", themes=None, spec=None, notes="") -> dict:
    return {"id": sid, "name": name, "channel": channel, "url": url, "sector": sector, "tier": tier, "kind": kind,
            "themes": themes or [], "notes": notes, "spec": spec or {}}


async def rows() -> list[dict]:
    from rejo.quant.sec import cik
    import httpx

    out: list[dict] = []
    async with session() as s:
        ents = (await s.scalars(select(Entity).where(Entity.in_universe.is_(True)).order_by(Entity.market_cap.desc().nulls_last()))).all()
    # Company news: English for US listings, home language + edition for the rest (local press covers them first).
    for e in ents:
        base = re.sub(r"\s*\(.*?\)", "", e.name)
        out.append(_row(f"company-news:{slug(e.ticker)}", f"{base} news", "Company news", None, e.sector, tier="C", kind="headline",
                        spec={"targets": [gnews_target(f'"{base}" {SIGNAL} when:2d')]}, notes=f"ticker {e.ticker}"))
        ed = edition(e.country)
        local = (e.meta or {}).get("local_name")
        if ed and ed[0].split("-")[0] != "en":
            out.append(_row(f"company-news-local:{slug(e.ticker)}", f"{local or base} news ({ed[1]}, {ed[0]})", "Company news (local)",
                            None, e.sector, tier="C", kind="headline",
                            spec={"targets": [gnews_target(f'"{local or base}" when:2d', ed)]},
                            notes=f"ticker {e.ticker}; home-market press in {ed[0]}"))
    # Filings per sector: one EDGAR source per sector, batched by CIK.
    by_sector: dict[str, dict[str, str]] = {}
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
        for e in ents:
            if "." in (e.ticker or ""):
                continue
            k = e.cik or (str(x) if (x := await cik(c, e.ticker.replace("-", "."))) or (x := await cik(c, e.ticker)) else None)
            if k:
                by_sector.setdefault(e.sector or "Other", {})[e.ticker] = str(int(k))
    for sec, ciks in sorted(by_sector.items()):
        out.append(_row(f"filings-ir:edgar-{slug(sec)}", f"SEC EDGAR filings: {sec}", "Filings & IR", "https://www.sec.gov/edgar", sec,
                        tier="A", kind="filing",
                        spec={"targets": [{"method": "edgar", "params": {"ciks": ciks, "fetch_documents": True,
                                                                         "forms": ["8-K", "10-Q", "10-K", "6-K", "20-F", "40-F"]}}]},
                        notes=f"{len(ciks)} companies"))
    for sec, outlets in TRADE_PRESS.items():
        for name, url in outlets:
            out.append(_row(f"trade-press-v2:{slug(name)}", name, "Trade press", url, None if sec == "Markets" else sec,
                            tier="B", spec={"urls": [url]}))
    for name, url, sec in REGULATORS:
        out.append(_row(f"regulators:{slug(name)}", name, "Regulators", url, sec, tier="A", kind="primary", spec={"urls": [url]}))
    for name, url in MACRO:
        out.append(_row(f"macro:{slug(name)}", name, "Macro & central banks", url, None, tier="A", kind="primary",
                        themes=["macro"], spec={"urls": [url]}))
    return out


async def write_and_upsert() -> dict:
    rs = await rows()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_id", "name", "channel", "sector", "tier", "kind", "url", "notes"])
        for r in rs:
            w.writerow([r["id"], r["name"], r["channel"], r["sector"] or "", r["tier"], r["kind"], r["url"] or "", r["notes"]])
    async with session() as s:
        for r in rs:
            st = insert(Source).values(id=r["id"], name=r["name"], channel=r["channel"], url=r["url"], sector=r["sector"], tier=r["tier"],
                                       kind=r["kind"], themes=r["themes"], notes=r["notes"], extra={"spec": r["spec"], "v2": True},
                                       layers=[], resolve_status="unresolved")
            await s.execute(st.on_conflict_do_update(index_elements=["id"], set_={
                "name": st.excluded.name, "channel": st.excluded.channel, "url": st.excluded.url, "sector": st.excluded.sector,
                "tier": st.excluded.tier, "kind": st.excluded.kind, "notes": st.excluded.notes, "extra": st.excluded.extra}))
        await s.commit()
    from collections import Counter

    return {"rows": len(rs), "by_channel": dict(Counter(r["channel"] for r in rs)), "csv": str(OUT)}


if __name__ == "__main__":
    print(asyncio.run(write_and_upsert()))

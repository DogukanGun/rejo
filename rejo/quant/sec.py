"""SEC XBRL company facts -> clean quarterly series.

Flow items (revenue, capex, ...) are filed as 3-month values and as fiscal year-to-date values (6, 9, 12 months);
cash-flow items often only year-to-date. A quarter is taken directly when filed, otherwise as the difference of
consecutive YTD values sharing the same start. Instants (inventory, cash) are taken per balance-sheet date.
The latest-filed value wins, so restatements replace originals."""

from __future__ import annotations

import asyncio
import logging
from datetime import date

import httpx

from rejo.config import settings

log = logging.getLogger(__name__)

# canonical key -> candidate us-gaap / ifrs tags (first present wins), kind
CONCEPTS: dict[str, tuple[list[str], str]] = {
    "revenue": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "Revenue"], "flow"),
    "cost_of_revenue": (["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfSales"], "flow"),
    "gross_profit": (["GrossProfit"], "flow"),
    "operating_income": (["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"], "flow"),
    "net_income": (["NetIncomeLoss", "ProfitLoss"], "flow"),
    "rnd": (["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"], "flow"),
    "capex": (["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"], "flow"),
    "operating_cash_flow": (["NetCashProvidedByUsedInOperatingActivities"], "flow"),
    "sbc": (["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"], "flow"),
    "eps_diluted": (["EarningsPerShareDiluted"], "flow"),
    "inventory": (["InventoryNet"], "instant"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], "instant"),
    "deferred_revenue": (["ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"], "instant"),
    "purchase_obligations": (["UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "PurchaseObligation"], "instant"),
}
_tickers: dict[str, int] = {}


def _h() -> dict:
    return {"User-Agent": settings().sec_user_agent}


async def cik(client: httpx.AsyncClient, ticker: str) -> int | None:
    if not _tickers:
        r = await client.get("https://www.sec.gov/files/company_tickers.json", headers=_h())
        _tickers.update({v["ticker"].upper(): int(v["cik_str"]) for v in r.json().values()})
    return _tickers.get(ticker.upper())


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def quarterize(facts: list[dict], kind: str) -> dict[str, dict]:
    """period_end -> {value, filed, accn, fiscal, form} for 3-month quarters (flows) or instants."""
    latest: dict[tuple, dict] = {}
    first: dict[tuple, dict] = {}
    for f in facts:
        if f.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A", "20-F", "6-K", "40-F"):
            continue
        key = (f.get("start"), f["end"])
        if key not in latest or f["filed"] > latest[key]["filed"]:
            latest[key] = f
        if key not in first or f["filed"] < first[key]["filed"]:
            first[key] = f
    # Value from the latest filing (restatements win); fiscal label from the original one (comparatives
    # re-filed a year later carry the later fiscal year).
    for key, f in latest.items():
        o = first[key]
        latest[key] = {**f, "fy": o.get("fy"), "fp": o.get("fp")}
    out: dict[str, dict] = {}
    if kind == "instant":
        for (_, end), f in latest.items():
            out[end] = {"value": f["val"], "filed": f["filed"], "accn": f["accn"], "fiscal": f"FY{f.get('fy')} {f.get('fp')}", "form": f["form"]}
        return out
    by_start: dict[str, list[dict]] = {}
    for (start, end), f in latest.items():
        if not start:
            continue
        d = _days(start, end)
        if 80 <= d <= 100:
            out[end] = {"value": f["val"], "filed": f["filed"], "accn": f["accn"], "fiscal": f"FY{f.get('fy')} {f.get('fp')}", "form": f["form"]}
        by_start.setdefault(start, []).append(f)
    for start, fs in by_start.items():
        fs.sort(key=lambda f: f["end"])
        for prev, cur in zip(fs, fs[1:]):
            if cur["end"] in out:
                continue
            gap = _days(prev["end"], cur["end"])
            if 80 <= gap <= 100 and _days(start, prev["end"]) >= 80:
                fp = cur.get("fp") if cur.get("fp") != "FY" else "Q4"
                out[cur["end"]] = {"value": cur["val"] - prev["val"], "filed": cur["filed"], "accn": cur["accn"],
                                   "fiscal": f"FY{cur.get('fy')} {fp}", "form": cur["form"], "derived_from_ytd": True}
    return out


async def facts(client: httpx.AsyncClient, ticker: str) -> dict[str, dict]:
    """canonical key -> {unit, quarters: {period_end: {...}}} (quarterly flows / instants)."""
    c = await cik(client, ticker)
    if c is None:
        return {}
    r = await client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json", headers=_h())
    if r.status_code != 200:
        return {}
    data = r.json().get("facts", {})
    pool = {**data.get("ifrs-full", {}), **data.get("us-gaap", {})}
    out: dict[str, dict] = {}
    for key, (tags, kind) in CONCEPTS.items():
        best: dict = {}
        unit = None
        for tag in tags:
            if tag not in pool:
                continue
            units = pool[tag]["units"]
            u = next((x for x in ("USD", "USD/shares") if x in units), next(iter(units)))
            q = quarterize(units[u], kind)
            # Companies switch tags over time (e.g. Revenues -> RevenueFromContract...): merge, newest tag first.
            for end, v in q.items():
                best.setdefault(end, v)
            unit = unit or u
        if best:
            out[key] = {"unit": "USD/share" if unit == "USD/shares" else unit, "quarters": best}
    return out


async def fetch_many(tickers: list[str]) -> dict[str, dict]:
    out = {}
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        for tk in tickers:
            try:
                out[tk] = await facts(client, tk)
            except Exception as exc:
                log.info("sec facts %s failed: %s", tk, exc)
                out[tk] = {}
            await asyncio.sleep(0.2)  # SEC fair access
    return out

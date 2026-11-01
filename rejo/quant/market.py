"""Market data per ticker (yfinance, unofficial): valuation, consensus, revisions, targets, surprises, positioning,
plus quarterly statements for filers whose quarters are not in XBRL (TSM, ASML). Tier B: market data, not a record."""

from __future__ import annotations

import logging
import math
from datetime import date

log = logging.getLogger(__name__)

INFO_KEYS = {"marketCap": "market_cap", "trailingPE": "pe_ttm", "forwardPE": "pe_forward",
             "priceToSalesTrailing12Months": "ps_ttm", "enterpriseToRevenue": "ev_sales", "enterpriseToEbitda": "ev_ebitda",
             "revenueGrowth": "revenue_growth_ttm", "grossMargins": "gross_margin_ttm", "operatingMargins": "operating_margin_ttm",
             "targetMeanPrice": "target_mean", "targetHighPrice": "target_high", "targetLowPrice": "target_low",
             "numberOfAnalystOpinions": "n_analysts", "recommendationMean": "rec_mean", "shortPercentOfFloat": "short_float",
             "heldPercentInstitutions": "inst_held", "beta": "beta", "currentPrice": "price", "currency": "currency",
             "financialCurrency": "fin_currency", "fiftyTwoWeekHigh": "high_52w", "fiftyTwoWeekLow": "low_52w"}


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return v if isinstance(v, str) else None


def _row(df, period: str, col: str):
    try:
        return _num(df.loc[period, col])
    except Exception:
        return None


def snapshot(ticker: str) -> dict:
    """Everything the market currently expects about one ticker, as plain JSON."""
    import yfinance as yf

    t = yf.Ticker(ticker)
    out: dict = {"ticker": ticker, "day": date.today().isoformat()}
    try:
        info = t.info or {}
        out.update({v: _num(info.get(k)) for k, v in INFO_KEYS.items()})
    except Exception as exc:
        log.info("info %s: %s", ticker, exc)
    try:
        re_ = t.revenue_estimate
        out["consensus"] = {p: {"revenue_avg": _row(re_, p, "avg"), "revenue_low": _row(re_, p, "low"), "revenue_high": _row(re_, p, "high"),
                                "revenue_growth": _row(re_, p, "growth"), "n": _row(re_, p, "numberOfAnalysts")}
                            for p in ("0q", "+1q", "0y", "+1y") if p in re_.index}
        ee = t.earnings_estimate
        for p in out["consensus"]:
            if p in ee.index:
                out["consensus"][p].update({"eps_avg": _row(ee, p, "avg"), "eps_growth": _row(ee, p, "growth")})
        tr = t.eps_trend
        for p in out["consensus"]:
            cur, d30, d90 = _row(tr, p, "current"), _row(tr, p, "30daysAgo"), _row(tr, p, "90daysAgo")
            out["consensus"][p]["eps_rev_30d"] = (cur / d30 - 1) if cur and d30 else None
            out["consensus"][p]["eps_rev_90d"] = (cur / d90 - 1) if cur and d90 else None
    except Exception as exc:
        log.info("estimates %s: %s", ticker, exc)
    try:
        eh = t.earnings_history
        out["surprises"] = [{"quarter": str(i)[:10], "eps_actual": _num(r["epsActual"]), "eps_est": _num(r["epsEstimate"]),
                             "surprise": _num(r["surprisePercent"])} for i, r in eh.iterrows()]
    except Exception as exc:
        log.info("surprises %s: %s", ticker, exc)
    try:
        cal = t.calendar or {}
        ed = cal.get("Earnings Date")
        out["next_earnings"] = str(ed[0]) if ed else None
    except Exception:
        out["next_earnings"] = None
    try:
        rs = t.recommendations_summary
        r0 = rs.iloc[0]
        out["recs"] = {k: int(r0[k]) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
    except Exception:
        pass
    if out.get("price") and out.get("target_mean"):
        out["target_upside"] = out["target_mean"] / out["price"] - 1
    return out


def quarterly_statements(ticker: str) -> dict[str, dict]:
    """Fallback quarterly figures in reporting currency: {metric: {unit, quarters: {end: {value}}}}."""
    import yfinance as yf

    t = yf.Ticker(ticker)
    out: dict[str, dict] = {}
    cur = None
    try:
        cur = (t.info or {}).get("financialCurrency")
    except Exception:
        pass
    rows = {"revenue": ["Total Revenue", "Operating Revenue"], "gross_profit": ["Gross Profit"],
            "operating_income": ["Operating Income"], "net_income": ["Net Income"], "rnd": ["Research And Development"],
            "eps_diluted": ["Diluted EPS"]}
    try:
        inc = t.quarterly_income_stmt
        for key, names in rows.items():
            name = next((n for n in names if n in inc.index), None)
            if name is None:
                continue
            q = {str(c)[:10]: {"value": _num(inc.loc[name, c])} for c in inc.columns if _num(inc.loc[name, c]) is not None}
            if q:
                out[key] = {"unit": f"{cur or 'USD'}/share" if key == "eps_diluted" else (cur or "USD"), "quarters": q}
        cf = t.quarterly_cashflow
        if "Capital Expenditure" in cf.index:
            out["capex"] = {"unit": cur or "USD", "quarters": {str(c)[:10]: {"value": -_num(cf.loc["Capital Expenditure", c])}
                                                             for c in cf.columns if _num(cf.loc["Capital Expenditure", c]) is not None}}
    except Exception as exc:
        log.info("statements %s: %s", ticker, exc)
    return out

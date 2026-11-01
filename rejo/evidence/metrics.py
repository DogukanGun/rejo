"""Canonical metric names, so readings of the same quantity line up across sources.

The extractor names metrics freely (1,500 distinct names in the first 5k claims). This maps them to
a stable key: lower snake case, unit/period suffixes split out, common synonyms folded. Deterministic.
"""

from __future__ import annotations

import re

PERIODS = {"qoq": "qoq", "yoy": "yoy", "mom": "mom", "quarter_over_quarter": "qoq", "year_over_year": "yoy",
           "annual_growth": "yoy", "quarterly": "qoq"}
UNIT_SUFFIX = re.compile(r"_(usd|usd_bn|usd_b|usd_m|bn|billion|million|pct|percent|percentage|gw|mw|tw|twh|gwh|units)$")
SYNONYMS = {
    "annualized_revenue": "arr", "annual_recurring_revenue": "arr", "run_rate_revenue": "arr", "revenue_run_rate": "arr",
    "capital_expenditure": "capex", "capital_expenditures": "capex", "capex_guidance": "capex",
    "funding": "funding_raised", "funding_round": "funding_raised", "raised": "funding_raised",
    "valuation_post_money": "valuation", "post_money_valuation": "valuation",
    "data_center_capacity": "datacenter_capacity", "dc_capacity": "datacenter_capacity",
    "hbm_price": "hbm_contract_price", "hbm_asp": "hbm_contract_price",
    "gpu_rental_price": "gpu_rental_price", "h100_rental_price": "gpu_rental_price_h100",
    "market_probability": "market_prob",
}


def canonical(metric: str | None) -> tuple[str | None, str | None]:
    if not metric:
        return None, None
    m = re.sub(r"[^a-z0-9]+", "_", metric.lower()).strip("_")
    period = None
    for suffix, p in PERIODS.items():
        if m.endswith("_" + suffix):
            m, period = m[: -len(suffix) - 1], p
            break
    m = UNIT_SUFFIX.sub("", m)
    m = SYNONYMS.get(m, m)
    return m or None, period

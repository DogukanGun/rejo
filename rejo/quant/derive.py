"""Derived quarterly metrics (margins, growth, intensities) and formatting. Pure functions."""

from __future__ import annotations

from datetime import date

RATIO = {"gross_margin", "operating_margin", "net_margin", "revenue_growth", "revenue_growth_qoq", "capex_intensity",
         "rnd_intensity", "eps_growth", "fcf_margin", "target_upside", "eps_revision_30d", "eps_surprise",
         "revenue_surprise", "consensus_revenue_growth"}
LABEL = {"revenue": "revenue", "gross_profit": "gross profit", "operating_income": "operating income", "net_income": "net income",
         "rnd": "R&D expense", "capex": "capital expenditure", "operating_cash_flow": "operating cash flow", "sbc": "stock-based compensation",
         "eps_diluted": "diluted EPS", "inventory": "inventory", "cash": "cash", "deferred_revenue": "deferred revenue",
         "purchase_obligations": "purchase obligations", "gross_margin": "gross margin", "operating_margin": "operating margin",
         "net_margin": "net margin", "revenue_growth": "year-over-year revenue growth", "revenue_growth_qoq": "sequential revenue growth",
         "capex_intensity": "capex as a share of revenue", "rnd_intensity": "R&D as a share of revenue", "fcf": "free cash flow",
         "fcf_margin": "free-cash-flow margin", "eps_growth": "year-over-year EPS growth", "cost_of_revenue": "cost of revenue"}


def _prior(ends: list[str], end: str, days: int, tol: int = 25) -> str | None:
    e = date.fromisoformat(end)
    best = None
    for x in ends:
        d = (e - date.fromisoformat(x)).days
        if abs(d - days) <= tol and (best is None or abs(d - days) < abs((e - date.fromisoformat(best)).days - days)):
            best = x
    return best


def derive(q: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """q: metric -> {period_end: value} (quarters). Returns derived metric -> {period_end: value}."""
    out: dict[str, dict[str, float]] = {k: {} for k in ("gross_margin", "operating_margin", "net_margin", "revenue_growth",
                                                         "revenue_growth_qoq", "capex_intensity", "rnd_intensity", "fcf",
                                                         "fcf_margin", "eps_growth")}
    rev = q.get("revenue", {})
    gp = dict(q.get("gross_profit", {}))
    for e, r in rev.items():
        if e not in gp and e in q.get("cost_of_revenue", {}):
            gp[e] = r - q["cost_of_revenue"][e]
    ends = sorted(rev)
    for e in ends:
        r = rev[e]
        if not r:
            continue
        for src, dst in (("operating_income", "operating_margin"), ("net_income", "net_margin"),
                         ("capex", "capex_intensity"), ("rnd", "rnd_intensity")):
            if e in q.get(src, {}):
                out[dst][e] = q[src][e] / r
        if e in gp:
            out["gross_margin"][e] = gp[e] / r
        if e in q.get("operating_cash_flow", {}) and e in q.get("capex", {}):
            out["fcf"][e] = q["operating_cash_flow"][e] - q["capex"][e]
            out["fcf_margin"][e] = out["fcf"][e] / r
        if (p := _prior(ends, e, 364)) and rev[p]:
            out["revenue_growth"][e] = r / rev[p] - 1
        if (p := _prior(ends, e, 91, 20)) and rev[p]:
            out["revenue_growth_qoq"][e] = r / rev[p] - 1
    eps = q.get("eps_diluted", {})
    for e in eps:
        if (p := _prior(sorted(eps), e, 364)) and eps[p] and eps[p] > 0:
            out["eps_growth"][e] = eps[e] / eps[p] - 1
    return {k: v for k, v in out.items() if v}


def money(v: float, unit: str = "USD") -> str:
    cur = unit.split("/")[0]
    sym = {"USD": "$", "EUR": "€", "TWD": "NT$", "JPY": "¥", "KRW": "₩", "GBP": "£"}.get(cur, cur + " ")
    a = abs(v)
    s = f"{a / 1e12:.2f}T" if a >= 1e12 else f"{a / 1e9:.2f}B" if a >= 1e9 else f"{a / 1e6:.1f}M" if a >= 1e6 else f"{a:,.2f}"
    return f"{'-' if v < 0 else ''}{sym}{s}"


def fmt(metric: str, v: float, unit: str) -> str:
    if metric in RATIO or unit == "ratio":
        return f"{v * 100:+.1f}%" if "growth" in metric or metric in ("eps_surprise", "revenue_surprise", "eps_revision_30d", "target_upside") else f"{v * 100:.1f}%"
    if metric == "pe_forward" or unit == "x":
        return f"{v:.1f}x"
    return money(v, unit)


def sentence(name: str, metric: str, v: float, unit: str, end: str, fiscal: str | None) -> str:
    when = f"the quarter ended {end}" + (f" ({fiscal})" if fiscal and "None" not in fiscal else "")
    lab = LABEL.get(metric, metric.replace("_", " "))
    if metric in ("inventory", "cash", "deferred_revenue", "purchase_obligations"):
        return f"{name} reported {lab} of {fmt(metric, v, unit)} at {end}."
    if "growth" in metric:
        return f"{name} {lab} was {fmt(metric, v, unit)} in {when}."
    return f"{name} {lab} was {fmt(metric, v, unit)} in {when}."

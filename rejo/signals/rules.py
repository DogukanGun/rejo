"""Filings -> signals. Pure functions over plain rows: no database, no network, no model.

A grant, an option exercise or tax withholding (codes A, M, F) is pay, not a view on the company: never a signal.
Dates are filing dates, so a signal never claims to have been knowable earlier than it was."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

from rejo.config import settings

CHIEF = re.compile(r"\b(chief executive|ceo|chief financial|cfo|principal (executive|financial) officer)\b", re.I)
_NOT_CHIEF = re.compile(r"\b(former|assistant|deputy|to the ceo|office of the)\b", re.I)
DEPART = re.compile(r"\b(resign\w*|retir(?:e|es|ed|ing|ement)|step(?:s|ped|ping)? down|depart(?:s|ed|ing|ure)?|terminat\w*|ceas\w*|separat(?:e|ed|ion)|"
                    r"remov(?:e|ed|al)|leave of absence|not (?:to )?(?:stand|seek|run) for re-?election|succeed(?:s|ing)?)\b", re.I)
APPOINT = re.compile(r"\b(appoint(?:s|ed|ment)|elected|named|promot(?:ed|es|ion)|succeed(?:s|ing)?|hired|reinstat(?:ed|es))\b", re.I)

_REPORTS = re.compile(r"\breport(?:s|ing)?\b.{0,60}?(?:chief (?:executive|financial) officer|CEO|CFO)", re.I)


@dataclass
class T:
    """One stored trade line, joined with its owner."""
    accession: str
    filed: date
    day: date
    code: str
    shares: float
    value: float | None
    held_after: float | None
    plan: bool
    acquired: bool
    owner_id: int | None
    owner: str
    role: str
    insider: bool      # officer or director (a 10% owner fund is not)
    url: str


@dataclass
class Signal:
    kind: str
    entity_id: int
    day: date
    title: str
    severity: int
    url: str
    dedupe_key: str
    detail: str = ""
    value: float | None = None
    officer_id: int | None = None
    meta: dict = field(default_factory=dict)
    accession: str | None = None


def is_chief(role: str) -> bool:
    """The company's CEO or CFO. 'CEO, Consumer Banking' or 'CEO CIB' runs a division: what follows must be another title."""
    m = CHIEF.search(role or "")
    if not m or _NOT_CHIEF.search(role):
        return False
    rest = re.sub(r"^(\s*officer)?\W*(and\W+)?", "", role[m.end():], flags=re.I)
    return not rest or bool(re.match(r"(pres|chair|chief|chf|director|dir|founder|co-?founder|ceo|cfo|coo|principal|treas|sec|interim|evp|svp|vp|"
                                     r"exec|senior|sr|vice|member|accounting|financial)", rest, re.I))


def usd(v: float) -> str:
    return f"${v / 1e9:,.2f}bn" if v >= 1e9 else f"${v / 1e6:,.1f}m" if v >= 1e6 else f"${v / 1e3:,.0f}k"


def _days(trades: list[T]) -> list[list[T]]:
    """One owner's filings of one day, together: a form holds 30 lines, so a large sale arrives split over several, each
    listing only some of the owner's accounts. Judged alone, every part would look like most of the holding."""
    by: dict[tuple, list[T]] = {}
    for t in trades:
        by.setdefault((t.filed, t.owner_id or t.accession), []).append(t)
    return sorted(by.values(), key=lambda g: (g[0].filed, min(t.accession for t in g)))


def _who(t: T) -> str:
    return f"{t.owner} ({t.role})" if t.role else t.owner


def insider_signals(entity_id: int, name: str, trades: list[T]) -> list[Signal]:
    """All insider-trade signals of one company over the trades given (any window; the same trades give the same keys)."""
    st = settings()
    out: list[Signal] = []
    buys: list[tuple[date, T, float]] = []
    sales: dict[int | str, list[tuple[date, float]]] = {}
    holdings: dict[int | str, list[tuple[date, float]]] = {}
    last_cluster: date | None = None
    for g in _days([t for t in trades if t.code != "144"]):
        t0 = min(g, key=lambda t: t.accession)
        if not t0.insider:
            continue
        who, year = t0.owner_id or t0.accession, t0.filed - timedelta(days=365)
        own = [t for t in g if not t.plan]
        bought = sum(t.value or 0 for t in own if t.code == "P" and t.acquired)
        if bought:
            if is_chief(t0.role) and bought >= st.signals_exec_buy_usd:
                out.append(Signal("exec_buy", entity_id, t0.filed, f"{_who(t0)} bought {usd(bought)} of {name} shares on the open market.",
                                  3 if bought >= 10 * st.signals_exec_buy_usd else 2, t0.url, f"exec_buy:{t0.accession}", value=bought,
                                  officer_id=t0.owner_id, accession=t0.accession))
            if bought >= st.signals_cluster_min_usd:
                buys.append((t0.filed, t0, bought))
                lo = t0.filed - timedelta(days=st.signals_cluster_days)
                recent = [b for b in buys if b[0] > lo]
                people = {b[1].owner_id or b[1].owner for b in recent}
                if len(people) >= st.signals_cluster_n and (last_cluster is None or last_cluster <= lo):
                    last_cluster = t0.filed
                    total = sum(b[2] for b in recent)
                    names = list(dict.fromkeys(_who(b[1]) for b in recent))
                    out.append(Signal("cluster_buy", entity_id, t0.filed,
                                      f"{len(people)} {name} insiders bought {usd(total)} of shares within {st.signals_cluster_days} days.",
                                      3, t0.url, f"cluster_buy:{t0.accession}", detail="; ".join(names[:8]) + ".", value=total,
                                      meta={"n": len(people)}, accession=t0.accession))
        held = max((t.held_after for t in g if t.held_after is not None), default=None)
        before = [h for d, h in holdings.get(who, []) if d >= year]
        s = [t for t in own if t.code == "S" and not t.acquired]
        sold_usd = sum(t.value or 0 for t in s)
        prior = [v for d, v in sales.get(who, []) if year <= d < t0.filed]
        if s and sold_usd >= st.signals_sale_min_usd:
            # Exercising options and selling the same shares is cashing in pay: only the net reduction counts.
            net = sum(t.shares for t in s) - sum(t.shares for t in g if t.code == "M" and t.acquired)
            # A filing may list only some accounts: compare with the largest holding the owner reported in a year.
            base = max([*before, *([net + held] if held is not None else [])], default=0.0)
            frac = min(net / base, 1.0) if net > 0 and base > 0 else 0.0
            mult = sold_usd / median(prior) if len(prior) >= 3 and median(prior) > 0 else 0.0
            why = []
            if frac > st.signals_sale_fraction:
                why.append(f"{frac:.0%} of their reported holding")
            if mult >= st.signals_sale_multiple:
                why.append(f"{mult:.0f}x their usual sale")
            if why:
                big = is_chief(t0.role) and sold_usd >= 10 * st.signals_sale_min_usd
                out.append(Signal("unusual_sale", entity_id, t0.filed,
                                  f"{_who(t0)} sold {usd(sold_usd)} of {name} shares outside a trading plan ({', '.join(why)}).",
                                  3 if big else 2, t0.url, f"unusual_sale:{t0.accession}", value=sold_usd, officer_id=t0.owner_id,
                                  meta={"fraction": round(frac, 3), "multiple": round(mult, 1)}, accession=t0.accession))
        all_sold = sum(t.value or 0 for t in g if t.code == "S" and not t.acquired)
        if all_sold:
            sales.setdefault(who, []).append((t0.filed, all_sold))
        if held is not None:
            holdings.setdefault(who, []).append((t0.filed, held))
    for t in trades:
        if t.code == "144" and not t.plan and (t.value or 0) >= st.signals_planned_min_usd:
            out.append(Signal("planned_sale", entity_id, t.filed, f"{_who(t)} gave notice of selling {usd(t.value)} of {name} shares (Form 144).",
                              1, t.url, f"planned_sale:{t.accession}", value=t.value, officer_id=t.owner_id, accession=t.accession))
    return out


def stake_signal(entity_id: int, name: str, cik: int, sector: str | None, st, filed: date, url: str, accession: str) -> Signal | None:
    """`st` is a parse.Stake on a filing listed under our company, as the subject or as the holder."""
    who = ", ".join(dict.fromkeys(h[0] for h in st.holders[:3])) or "A holder"
    pct = f"{st.percent:g}%" if st.percent is not None else "a stake"
    if st.issuer_cik == cik:
        if st.form.upper() != "SCHEDULE 13D":    # 13G is passive, /A are updates: context, not a signal
            return None
        return Signal("new_13d", entity_id, filed, f"{who} disclosed {pct} of {name} on Schedule 13D.", 3, url,
                      f"new_13d:{accession}:{entity_id}", detail=st.purpose[:600], value=st.percent, accession=accession)
    # A bank or asset manager reports holdings all day; a chip maker taking a stake is a decision.
    if any(c == cik for _, c in st.holders) and st.form.upper() in ("SCHEDULE 13D", "SCHEDULE 13G") and sector != "Financials":
        return Signal("stake_taken", entity_id, filed, f"{name} disclosed {pct} of {st.issuer_name}.", 2, url,
                      f"stake_taken:{accession}:{entity_id}", value=st.percent, meta={"issuer_cik": st.issuer_cik}, accession=accession)
    return None


def item_signal(entity_id: int, name: str, code: str, text: str, filed: date, url: str, accession: str) -> Signal | None:
    """An 8-K item that changes who runs the company or whether its books can be trusted."""
    if code == "4.01":
        return Signal("auditor_change", entity_id, filed, f"{name} changed its auditor (8-K item 4.01).", 3, url,
                      f"8k:4.01:{accession}:{entity_id}", detail=text, accession=accession)
    if code == "4.02":
        return Signal("non_reliance", entity_id, filed, f"{name} said past financial statements should not be relied on (8-K item 4.02).", 3, url,
                      f"8k:4.02:{accession}:{entity_id}", detail=text, accession=accession)
    if code != "5.02":
        return None
    out, inn = bool(DEPART.search(text)), bool(APPOINT.search(text))
    # The CEO/CFO must be in the sentence that changes, not merely whom somebody reports to.
    chief = any(CHIEF.search(_REPORTS.sub("", x)) and (DEPART.search(x) or APPOINT.search(x)) for x in re.split(r"(?<=[a-z)”\"])\.\s", text))
    what = "an executive or director departure" if out else "an executive or director appointment" if inn else "executive terms"
    sev = 3 if chief else 2 if out else 1
    return Signal("exec_change", entity_id, filed, f"{name} reported {what} (8-K item 5.02).", sev, url,
                  f"8k:5.02:{accession}:{entity_id}", detail=text, meta={"departure": out, "appointment": inn, "chief": chief}, accession=accession)

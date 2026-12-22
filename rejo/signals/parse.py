"""SEC ownership XML -> plain facts. Only professional facts leave this module: who (SEC owner CIK, name, role), what was
traded, how much is held. Addresses, signatures and the nature of indirect ownership are read past, never returned."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime

_ORG = re.compile(r"\b(inc|corp|corporation|co|company|llc|l\.?p|lp|ltd|limited|plc|trust|fund|funds|partners|holdings?|group|capital|"
                  r"management|advisors?|bank|n\.?v|s\.?a|ag|foundation|partnership|investments?|ventures?|associates)\b\.?", re.I)
_SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v", "md", "phd"}


@dataclass
class Owner:
    cik: str
    name: str
    role: str
    is_officer: bool
    is_director: bool


@dataclass
class Trade:
    line: int
    day: date
    code: str
    acquired: bool
    shares: float
    price: float | None

    @property
    def value(self) -> float | None:
        return self.shares * self.price if self.price else None


@dataclass
class Ownership:
    form: str
    issuer_cik: int
    owners: list[Owner]
    trades: list[Trade] = field(default_factory=list)
    held_after: float | None = None    # the owner's total common holding after the filing, all accounts
    plan_10b5_1: bool = False
    original: date | None = None       # amendments: when the filing they correct was submitted

    @property
    def owner(self) -> Owner | None:
        """Joint filings list several owners for one trade: the officer, else the director, else the first."""
        return next((o for o in self.owners if o.is_officer), None) or next((o for o in self.owners if o.is_director), None) \
            or (self.owners[0] if self.owners else None)


@dataclass
class Planned:
    issuer_cik: int
    owner_cik: str
    owner_name: str
    role: str
    shares: float
    value: float
    day: date
    plan_10b5_1: bool


@dataclass
class Stake:
    form: str
    issuer_cik: int
    issuer_name: str
    event_day: date | None
    holders: list[tuple[str, int | None]]   # (name, cik)
    percent: float | None
    purpose: str


def _tree(raw: bytes | str) -> ET.Element:
    """Parse and drop namespaces: each SEC schema has its own, and the element names do not collide."""
    root = ET.fromstring(raw)
    for e in root.iter():
        e.tag = e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""
    return root


def _txt(e: ET.Element | None, path: str) -> str:
    """Element text; Form 4 wraps most values in <value>."""
    if e is None:
        return ""
    x = e.find(path)
    if x is None:
        return ""
    v = x.find("value")
    return ((v if v is not None else x).text or "").strip()


def _num(s: str) -> float | None:
    try:
        return float(s.replace(",", "").replace("$", "").replace("%", "")) if s else None
    except ValueError:
        return None


def _day(s: str) -> date | None:
    s = s.strip()[:10]
    for f in ("%Y-%m-%d", "%m/%d/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def day_any(s: str) -> date | None:
    """Also the data sets' '30-SEP-2026'."""
    s = (s or "").strip()
    try:
        return datetime.strptime(s.title(), "%d-%b-%Y").date()
    except ValueError:
        return _day(s)


def _flag(s: str) -> bool:
    return s.strip().lower() in ("1", "true", "y", "yes")


def display_name(raw: str) -> str:
    """EDGAR writes people as 'Last First Middle'; organisations stay as filed."""
    raw = re.sub(r"\s+", " ", raw).strip()
    if not raw or _ORG.search(raw) or "/" in raw:
        return raw
    parts = raw.split(" ")
    tail = [p for p in parts[1:] if p.lower().strip(".,") in _SUFFIX]
    mid = [p for p in parts[1:] if p.lower().strip(".,") not in _SUFFIX]
    out = " ".join([*mid, parts[0], *tail]) if mid else raw
    if out.isupper():
        out = " ".join(p if p.lower().strip(".") in _SUFFIX else p.title() for p in out.split(" "))
    return out.replace(",", "")


def convertible(title: str) -> bool:
    """A founder's Class B sits in the derivative table because it converts into the listed class: it is a holding."""
    t = title.lower()
    return "class b" in t and bool(re.search(r"common|ordinary", t)) and not re.search(r"option|right|unit|warrant|award", t)


_TITLE = re.compile(r"\b(Chief Executive Officer|CEO|Chief Financial Officer|CFO|Chief [A-Z][a-z]+ Officer|General Counsel|President)\b")


def role_of(title: str, remarks: str) -> str:
    """Long titles are filed as 'See Remarks': only the title is taken from there, never the rest of the note."""
    if not re.search(r"\bremark|\bfootnote", title, re.I):
        return title
    m = [x.group(0) for x in _TITLE.finditer(remarks or "")]
    chief = next((x for x in m if re.search(r"executive|financial|ceo|cfo", x, re.I)), None)
    return chief or (m[0] if m else "Officer")


def _owner(o: ET.Element, remarks: str = "") -> Owner:
    rel = o.find("reportingOwnerRelationship")
    officer, director = _flag(_txt(rel, "isOfficer")), _flag(_txt(rel, "isDirector"))
    role = role_of(_txt(rel, "officerTitle"), remarks) if officer else ""
    role = role or ("Director" if director else "10% owner" if _flag(_txt(rel, "isTenPercentOwner")) else "")
    return Owner(cik=_txt(o, "reportingOwnerId/rptOwnerCik").lstrip("0"), name=display_name(_txt(o, "reportingOwnerId/rptOwnerName")),
                 role=role[:120], is_officer=officer, is_director=director)


def ownership(raw: bytes | str) -> Ownership:
    """Forms 3, 4, 5 and their amendments. Only common-stock (non-derivative) lines become trades."""
    r = _tree(raw)
    if r.tag != "ownershipDocument":
        raise ValueError(f"not an ownership document: {r.tag}")
    out = Ownership(form=_txt(r, "documentType"), issuer_cik=int(_txt(r, "issuer/issuerCik")),
                    owners=[_owner(o, _txt(r, "remarks")) for o in r.findall("reportingOwner")], plan_10b5_1=_flag(_txt(r, "aff10b5One")),
                    original=_day(_txt(r, "dateOfOriginalSubmission")))
    held: dict[tuple, float] = {}   # one bucket per security and account; the note itself is not kept
    table = r.find("nonDerivativeTable")
    for i, t in enumerate(table if table is not None else []):
        key = (_txt(t, "securityTitle").lower(), _txt(t, "ownershipNature/directOrIndirectOwnership"),
               _txt(t, "ownershipNature/natureOfOwnership").lower())
        after = _num(_txt(t, "postTransactionAmounts/sharesOwnedFollowingTransaction"))
        if after is not None:
            held[key] = after
        if t.tag != "nonDerivativeTransaction":
            continue
        day = _day(_txt(t, "transactionDate"))
        shares = _num(_txt(t, "transactionAmounts/transactionShares"))
        code = _txt(t, "transactionCoding/transactionCode")
        if not (day and shares and code):
            continue
        out.trades.append(Trade(line=i, day=day, code=code, shares=shares,
                                acquired=_txt(t, "transactionAmounts/transactionAcquiredDisposedCode") == "A",
                                price=_num(_txt(t, "transactionAmounts/transactionPricePerShare"))))
    table = r.find("derivativeTable")
    for t in (table if table is not None else []):
        after = _num(_txt(t, "postTransactionAmounts/sharesOwnedFollowingTransaction"))
        if after is not None and convertible(_txt(t, "securityTitle")):
            held[(_txt(t, "securityTitle").lower(), _txt(t, "ownershipNature/directOrIndirectOwnership"),
                  _txt(t, "ownershipNature/natureOfOwnership").lower())] = after
    out.held_after = sum(held.values()) if held else None
    return out


def planned(raw: bytes | str) -> Planned | None:
    """Form 144: notice of a proposed sale. None when it is incomplete."""
    r = _tree(raw)
    iss = r.find(".//issuerInfo")
    sec = [(_num(_txt(x, "noOfUnitsSold")), _num(_txt(x, "aggregateMarketValue")), _day(_txt(x, "approxSaleDate")))
           for x in r.findall(".//securitiesInformation")]
    sec = [x for x in sec if x[0] and x[1] and x[2]]
    if iss is None or not sec:
        return None
    return Planned(issuer_cik=int(_txt(iss, "issuerCik")), owner_cik=_txt(r, ".//filerCredentials/cik").lstrip("0"),
                   owner_name=_txt(iss, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold"),
                   role=", ".join(x.text.strip() for x in iss.findall(".//relationshipToIssuer") if x.text)[:120],
                   shares=sum(x[0] for x in sec), value=sum(x[1] for x in sec), day=min(x[2] for x in sec),
                   plan_10b5_1=bool(_txt(r, ".//planAdoptionDates/planAdoptionDate")))


def stake(raw: bytes | str) -> Stake:
    """Schedule 13D / 13G. The issuer is the company whose shares are held; the filer is somebody else, usually."""
    r = _tree(raw)
    head = r.find(".//coverPageHeader")
    iss = head.find("issuerInfo") if head is not None else None
    cik = _txt(iss, "issuerCIK") or _txt(iss, "issuerCik")
    if not cik:
        raise ValueError("no issuer CIK")
    people = r.findall(".//reportingPersonInfo") or r.findall(".//coverPageHeaderReportingPersonDetails")
    holders, pct = [], None
    for p in people:
        name = _txt(p, "reportingPersonName")
        c = _txt(p, "reportingPersonCIK").lstrip("0")
        if name:
            holders.append((name, int(c) if c.isdigit() else None))
        v = next((x for x in (_num(_txt(p, t)) for t in ("percentOfClass", "classPercent")) if x is not None), None)
        pct = max(pct or 0.0, v) if v is not None else pct
    return Stake(form=_txt(r, ".//submissionType"), issuer_cik=int(cik), issuer_name=_txt(iss, "issuerName"),
                 event_day=_day(_txt(head, "dateOfEvent") or _txt(head, "eventDateRequiresFilingThisStatement")),
                 holders=holders, percent=pct, purpose=re.sub(r"\s+", " ", _txt(r, ".//item4/transactionPurpose"))[:1500])


_ITEM = re.compile(r"Item\s*(\d\.\d\d)\s*[.:\-–—]?", re.I)
_CAPTION = re.compile(r"^\W*(Departures? of Directors.{0,300}?Compensat\w+ Arrangements of Certain Officers|Departures? of Directors.{0,120}?Officers|"
                      r"Changes in Registrant.s Certifying Accountants?|Non-Reliance on Previously Issued.{0,160}?(?:Review|Report))\b[.;:\s]*", re.I)


def item_text(body: str, code: str, limit: int = 700) -> str:
    """The text under one 8-K item, up to the next item or the signatures (filing captions dropped)."""
    ms = list(_ITEM.finditer(body))
    for i, m in enumerate(ms):
        if m.group(1) != code:
            continue
        end = next((x.start() for x in ms[i + 1:] if x.group(1) != code), len(body))
        t = re.split(r"\bSIGNATURES?\b", body[m.end():end])[0]
        t = re.sub(r"\s+", " ", _CAPTION.sub("", re.sub(r"\s+", " ", t))).strip(" .;:-")
        if len(t) > 60:
            return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + " ..."
    return ""

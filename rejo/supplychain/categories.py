"""One vocabulary for supply categories, whatever words a source or the model used."""

from __future__ import annotations

import re

CATEGORIES = ("Raw materials & ingredients", "Packaging", "Co-manufacturing", "Components & parts", "Equipment & technology",
              "Logistics & distribution", "Energy & utilities", "Services & marketing", "Licensing & IP", "Customers", "Other")

_RULES: list[tuple[str, str]] = [
    ("Customers", r"\bcustomer|retail(er)?s?\b|wholesal|distributor of our|buyer"),
    ("Licensing & IP", r"licen[cs]|trademark|\bip\b|royalt|franchis"),
    ("Co-manufacturing", r"co-?man|co-?pack|contract manufactur|bottl|toll|third-party manufactur|copack|foundry"),
    ("Packaging", r"packag|carton|corrugat|\bcan(s)?\b|bottle|pet\b|resin|film|label|pulp|paper|fib(er|re)|glass|alumin|closure|container"),
    ("Raw materials & ingredients", r"ingredient|cocoa|chocolat|sugar|sweeten|palm|oil|dairy|milk|grain|corn|potato|flavou?r|nut|fruit|"
                                    r"soy|wheat|commodit|raw material|agricult|refiner|mill\b|mills|steel|copper|lithium|chemical|metal|ore\b"),
    ("Components & parts", r"component|part\b|parts|semiconductor|chip|module|battery|cell\b|sensor|board|memory|display"),
    ("Equipment & technology", r"equipment|machin|automation|software|technolog|it\b|cloud|robot|tool"),
    ("Logistics & distribution", r"logistic|freight|transport|warehous|distribut|shipping|fulfil|3pl|trucking|import"),
    ("Energy & utilities", r"energy|electric|renewable|power|solar|wind|\bgas\b|utility|ppa"),
    ("Services & marketing", r"service|marketing|advertis|agency|consult|research|data|insight|audit|staffing"),
]


def canonical(*texts: str | None) -> str:
    t = " ".join(x for x in texts if x).lower()
    for cat, rx in _RULES:
        if re.search(rx, t):
            return cat
    return "Other"

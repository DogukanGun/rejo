"""Numeric receipts: an extracted value must be found in its own quote, at the right scale.

The failure this kills: an AI reading "Revenue 4,523" under a table headed "(in thousands)" and reporting
$4,523 instead of $4.5M — or inventing a number that is in no quote at all.

verify(value, unit, quote, context) -> Verdict
  ok         the value appears in the quote (after applying any scale word next to it, or the document's
             "(in thousands|millions|billions)" convention)
  rescaled   it appears only after applying the document scale; verified_value is the corrected value
  derived    simple, shown arithmetic on quoted numbers (sum, midpoint, ratio, % change, "eightfold"):
             Dragonfly's tier D — "derived here, arithmetic shown"
  mismatch   no number in the quote matches -> the claim is 'unverified' and never shown as a fact
  no_value   nothing to check
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NUM = re.compile(r"(?<![\w.])([-+−–]?\$?\s?\d{1,3}(?:[,\s]\d{3})+(?:\.\d+)?|[-+−–]?\$?\s?\d+(?:\.\d+)?)\s*(%|percent|pct|bps|basis points|"
                  r"k\b|thousand|m\b|mn\b|mm\b|million|b\b|bn\b|billion|t\b|tn\b|trillion|x\b)?", re.I)
_WORD_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
               "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
_DOC_SCALE = re.compile(r"\(?\s*(?:in|amounts in|dollars in|\$ in)\s+(thousands|millions|billions)\b", re.I)
_DOC_FACTOR = {"thousands": 1e3, "millions": 1e6, "billions": 1e9}
TOL = 0.006  # 0.6% relative: covers rounding in "1.2 billion" vs 1,234,000,000

# Numbers written as words. Multipliers carry both the factor (8 for "eightfold") and, where natural, a % change.
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
          "dozen": 12, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_MULT = {"twice": 2, "double": 2, "doubled": 2, "doubling": 2, "triple": 3, "tripled": 3, "tripling": 3,
         "quadruple": 4, "quadrupled": 4, "halve": 0.5, "halved": 0.5, "half": 0.5}
_FOLD = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|hundred|\d+(?:\.\d+)?)[- ]?fold\b", re.I)


@dataclass(frozen=True)
class Verdict:
    status: str
    verified_value: float | None
    note: str


def numbers(text: str) -> list[tuple[float, float, str]]:
    """(raw number, scale from an adjacent word, suffix) for every number in text."""
    out = []
    for m in _NUM.finditer(text):
        raw = re.sub(r"[,\s$]", "", m.group(1)).replace("−", "-").replace("–", "-")
        try:
            v = float(raw)
        except ValueError:
            continue
        suf = (m.group(2) or "").lower()
        out.append((v, _WORD_SCALE.get(suf, 1.0), suf))
    return out


def word_numbers(text: str) -> list[float]:
    t = text.lower()
    out = [float(v) for w, v in _WORDS.items() if re.search(rf"\b{w}\b", t)]
    for w, v in _MULT.items():
        if re.search(rf"\b{w}\b", t):
            out += [v, (v - 1) * 100]          # "halved" -> 0.5 and -50(%); "doubled" -> 2 and +100(%)
    for m in _FOLD.finditer(t):
        g = m.group(1)
        out.append(float(_WORDS.get(g, g)) if not g.replace(".", "").isdigit() else float(g))
    return out


def derived(value: float, nums: list[float]) -> str | None:
    """Simple arithmetic the extractor may legitimately have done: sum, midpoint, ratio, % -> multiplier."""
    for i, a in enumerate(nums):
        if _close(value, 1 + a / 100) and a != 0:
            return f"{a:g}% expressed as a multiplier"
        if _close(value, -a) and a != 0:
            return f"sign of {a:g} from wording"
        for b in nums[i + 1:]:
            if _close(value, a + b):
                return f"sum of {a:g} and {b:g}"
            if _close(value, (a + b) / 2):
                return f"midpoint of {a:g} and {b:g}"
            for x, y in ((a, b), (b, a)):
                if y and _close(value, x / y):
                    return f"ratio {x:g} / {y:g}"
                if y and _close(value, (x / y - 1) * 100):
                    return f"change from {y:g} to {x:g}"
    return None


def doc_scale(context: str) -> float | None:
    m = _DOC_SCALE.search(context or "")
    return _DOC_FACTOR[m.group(1).lower()] if m else None


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    return abs(a - b) <= TOL * max(abs(a), abs(b), 1e-12)


def verify(value: float | None, unit: str | None, quote: str, context: str = "") -> Verdict:
    if value is None:
        return Verdict("no_value", None, "")
    found = numbers(quote) + [(w, 1.0, "word") for w in word_numbers(quote)]
    if not found:
        return Verdict("mismatch", None, "no number in the quote")
    for raw, scale, suf in found:
        # Exact, same-scale match ("12%" -> 12; "1.2 billion" -> 1.2 or 1.2e9; "$450" -> 450)
        for cand in {raw, raw * scale}:
            if _close(value, cand) or _close(abs(value), abs(cand)):
                return Verdict("ok", value, f"matches '{raw:g}{(' ' + suf) if suf else ''}' in quote")
    ds = doc_scale(context)
    if ds:
        for raw, scale, _ in found:
            if scale == 1.0 and _close(value, raw):
                return Verdict("rescaled", raw * ds, f"document reports in units of {ds:g}; normalised")
            if scale == 1.0 and _close(value, raw * ds):
                return Verdict("ok", value, f"matches {raw:g} × {ds:g} (document scale)")
    expanded = sorted({r for r, _, _ in found} | {r * sc for r, sc, _ in found})
    if (how := derived(value, expanded)) is not None:
        return Verdict("derived", value, f"derived: {how}")
    return Verdict("mismatch", None, f"value {value:g} not found in quote numbers {[f'{r:g}' for r, _, _ in found][:6]}")

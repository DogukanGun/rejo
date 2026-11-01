"""Structure -> Markdown. Deterministic, so every note reads the same and the front matter parses back."""

from __future__ import annotations

import json
import re

from rejo.notes.schema import CompanyNoteOut, EdgeNoteOut, Line

KIND_LABEL = {"supplier_of": "supplies", "competitor_of": "competes with", "partner_of": "partners with", "peer": "is a peer of"}


def _cite(ids: list[int]) -> str:
    return "".join(f" [C{i}]" for i in ids)


def _lines(ls: list[Line]) -> str:
    return "\n".join(f"- {l.text}{_cite(l.claim_ids)}" for l in ls) or "- (nothing yet)"


def front(meta: dict) -> str:
    return "---\n" + "\n".join(f"{k}: {json.dumps(v, default=str, ensure_ascii=False)}" for k, v in meta.items()) + "\n---\n"


def parse_front(md: str) -> dict:
    m = re.match(r"---\n(.*?)\n---\n", md, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(": ")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def company(meta: dict, n: CompanyNoteOut, connections: list[str], theses: list[str]) -> str:
    nums = "\n".join(f"| {x.label} | {x.value} | [C{x.claim_id}] |" for x in n.key_numbers)
    return (front(meta) + f"# {meta['name']}" + (f" ({meta['ticker']})" if meta.get("ticker") else "") + "\n\n"
            f"> {n.headline}\n\n"
            f"## What it is\n{n.what_it_is}\n\n"
            f"## Current story\n{_lines(n.current_story)}\n\n"
            "## Key numbers\n" + ("| Measure | Value | Receipt |\n|---|---|---|\n" + nums if nums else "- (no measured numbers yet)") + "\n\n"
            "## Live theses\n" + ("\n".join(f"- {t}" for t in theses) or "- none") + "\n\n"
            "## Most important connections\n" + ("\n".join(f"- {c}" for c in connections) or "- none mapped") + "\n\n"
            f"## What changed\n{_lines(n.what_changed) if n.what_changed else '- first version'}\n\n"
            "## Open questions\n" + ("\n".join(f"- {q}" for q in n.open_questions) or "- none") + "\n")


def edge(meta: dict, n: EdgeNoteOut, ripples: list[str]) -> str:
    nums = "\n".join(f"| {x.label} | {x.value} | [C{x.claim_id}] |" for x in n.key_numbers)
    title = f"{meta['a_name']} {KIND_LABEL.get(meta['link_kind'], meta['link_kind'])} {meta['b_name']}"
    basis = "" if meta.get("basis") == "evidence" else "\n_Structural note: no evidence names both companies yet; built from each company's own record and the link facts._\n"
    return (front(meta) + f"# {title}\n\n> {n.headline}\n{basis}\n"
            f"## Current state\n{_lines(n.current_state)}\n\n"
            f"## How they depend on each other\n{n.dependency} ({_who(n.who_depends, meta)})\n\n"
            "## Key numbers\n" + ("| Measure | Value | Receipt |\n|---|---|---|\n" + nums if nums else "- (no shared numbers yet)") + "\n\n"
            "## What would break or strengthen it\n" + ("\n".join(f"- {x}" for x in n.break_or_strengthen) or "- not assessed") + "\n\n"
            "## Read-across history\n" + ("\n".join(f"- {r}" for r in ripples) or "- none recorded") + "\n\n"
            f"## What changed\n{_lines(n.what_changed) if n.what_changed else '- first version'}\n")


def _who(w: str, meta: dict) -> str:
    a, b = meta["a_name"], meta["b_name"]
    return {"A_on_B": f"{a} depends on {b}", "B_on_A": f"{b} depends on {a}", "mutual": "mutual dependence",
            "rivals": "rivals", "unknown": "dependence unknown"}.get(w, w)


def body_without_front(md: str) -> str:
    return re.sub(r"^---\n.*?\n---\n", "", md, count=1, flags=re.S)

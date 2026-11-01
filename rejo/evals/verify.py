"""Verification eval: the harness arms against the hand-labelled claims (`labels`, filled in /admin/labels).

  A  the flow before the harness: the truth machine's status read as a verdict
  B  + fixed search on the claim and CRAG-style passage grading
  C  + decomposition (SAFE-style), the research loop with counter-search and lessons, audit escalation

Model, corpus and per-claim budget are the same for every arm; runs are dry (persist=False, no reuse), so the eval
writes no verdicts and moves no theses. B and C spend real money on the verify ledger (~$0.05-0.15 per claim).

    uv run python -m rejo.evals verify --arm A
    uv run python -m rejo.evals verify --arm C --limit 20
Reports: data/evals/verify-<arm>-<stamp>.json and docs/evals/verify-<date>.md (all arms run so far).
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from rejo.db import Label, session

OUT = Path("data/evals")
DOCS = Path("docs/evals")
ABSTAIN = {"INSUFFICIENT", "ATTRIBUTED_ONLY"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(p, 3), round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


def _norm(s: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


def covers(pred: dict, lb: Label) -> bool:
    """Does the harness's supporting evidence match the passage the labeller accepted (same page or same words)?"""
    want, url = _norm(lb.passage), (lb.passage_url or "").split("#")[0].rstrip("/")
    for e in pred.get("evidence") or []:
        if url and (e.get("url") or "").split("#")[0].rstrip("/") == url:
            return True
        got = _norm(e.get("quote"))
        if want and got and len(want & got) / max(1, min(len(want), len(got))) >= 0.6:
            return True
    return False


async def run(arm: str, limit: int | None = None, concurrency: int = 2) -> dict:
    from rejo.harness.verify import verify_claim

    async with session() as s:
        labels = (await s.scalars(select(Label).where(Label.verdict.is_not(None), Label.target == "claim")
                                  .order_by(Label.id))).all()
    labels = labels[:limit] if limit else labels
    sem = asyncio.Semaphore(concurrency)
    rows: list[dict] = []

    async def one(lb: Label) -> None:
        async with sem:
            t0 = time.monotonic()
            try:
                p = await verify_claim(lb.claim_id, arm=arm, persist=False, allow_reuse=False)
                err = p.get("error")
            except Exception as exc:  # one failure is a row in the report, not the end of the eval
                p, err = {}, f"{type(exc).__name__}: {exc}"
            rows.append({"label_id": lb.id, "claim_id": lb.claim_id, "category": lb.category, "label": lb.verdict,
                         "pred": p.get("verdict"), "moves_thesis": p.get("moves_thesis"), "usd": p.get("usd") or 0.0,
                         "seconds": round(time.monotonic() - t0, 2), "covers": covers(p, lb) if p else False,
                         "dropped": len(p.get("dropped") or []), "error": err, "stopped": p.get("stopped")})

    await asyncio.gather(*(one(lb) for lb in labels))
    return {"arm": arm, "n": len(rows), "metrics": metrics(rows), "rows": sorted(rows, key=lambda r: r["label_id"])}


def metrics(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["error"] and r["pred"]]
    pred_sup = [r for r in ok if r["pred"] == "SUPPORTED"]
    lab_sup = [r for r in ok if r["label"] == "SUPPORTED"]
    lab_con = [r for r in ok if r["label"] == "CONTRADICTED"]
    lab_abs = [r for r in ok if r["label"] in ABSTAIN]
    true_sup = [r for r in pred_sup if r["label"] == "SUPPORTED"]
    correct = [r for r in ok if r["pred"] == r["label"]]
    id_date = [r for r in pred_sup if r["category"] == "identity_date"]
    m = {
        "accuracy": wilson(len(correct), len(ok)),
        # Of everything the arm called SUPPORTED, how much was not: the number that matters most for a fact pool.
        "false_support_rate": wilson(len(pred_sup) - len(true_sup), len(pred_sup)),
        "support_recall": wilson(len(true_sup), len(lab_sup)),
        "passage_coverage": wilson(sum(r["covers"] for r in true_sup), len(true_sup)),
        "contradiction_catch": wilson(sum(r["pred"] in ("CONTRADICTED", "MIXED") for r in lab_con), len(lab_con)),
        "correct_abstention": wilson(sum(r["pred"] in ABSTAIN for r in lab_abs), len(lab_abs)),
        "identity_date_false_support": wilson(sum(r["label"] != "SUPPORTED" for r in id_date), len(id_date)),
        "errors": sum(1 for r in rows if r["error"]),
        "usd_total": round(sum(r["usd"] for r in rows), 4),
        "usd_per_correct_verdict": round(sum(r["usd"] for r in rows) / max(1, len([r for r in correct if r["pred"] not in ABSTAIN])), 4),
        "seconds_mean": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 2),
        "seconds_p90": sorted(r["seconds"] for r in rows)[int(0.9 * (len(rows) - 1))] if rows else None,
        "confusion": {f"{lab}->{pred}": sum(1 for r in ok if r["label"] == lab and r["pred"] == pred)
                      for lab in sorted({r["label"] for r in ok}) for pred in sorted({r["pred"] for r in ok})},
    }
    moves = [r for r in ok if r.get("moves_thesis") is not None]
    if moves:  # arm A: what the old flow would have let into a thesis
        m["false_move_rate"] = wilson(sum(r["moves_thesis"] and r["label"] != "SUPPORTED" for r in moves),
                                      sum(bool(r["moves_thesis"]) for r in moves))
    return m


def report(results: list[dict]) -> str:
    keys = ["accuracy", "false_support_rate", "support_recall", "passage_coverage", "contradiction_catch",
            "correct_abstention", "identity_date_false_support", "false_move_rate"]
    fmt = lambda v: "—" if v is None else (f"{v[0]:.0%} ({v[1]:.0%}–{v[2]:.0%})" if isinstance(v, tuple | list) else str(v))
    lines = [f"# Verification eval · {datetime.now(timezone.utc):%Y-%m-%d}", "",
             "Hand-labelled claims; rates with 95% Wilson intervals. Small samples: read the intervals, not the points.", "",
             "| metric | " + " | ".join(f"arm {r['arm']} (n={r['n']})" for r in results) + " |",
             "|---|" + "---|" * len(results)]
    for k in keys + ["errors", "usd_total", "usd_per_correct_verdict", "seconds_mean", "seconds_p90"]:
        lines.append(f"| {k} | " + " | ".join(fmt(r["metrics"].get(k)) for r in results) + " |")
    for r in results:
        bad = [x for x in r["rows"] if x["pred"] == "SUPPORTED" and x["label"] != "SUPPORTED"][:10]
        if bad:
            lines += ["", f"## Arm {r['arm']}: false supports (first {len(bad)})", ""]
            lines += [f"- claim #{x['claim_id']} [{x['category']}] labelled {x['label']}" for x in bad]
    return "\n".join(lines) + "\n"


def main(arm: str, limit: int | None) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    res = asyncio.run(run(arm, limit))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    (OUT / f"verify-{arm}-{stamp}.json").write_text(json.dumps(res, indent=1, default=str))
    latest = {}
    for f in sorted(OUT.glob("verify-*-*.json")):
        d = json.loads(f.read_text())
        latest[d["arm"]] = d
    (DOCS / f"verify-{datetime.now(timezone.utc):%Y-%m-%d}.md").write_text(report([latest[a] for a in sorted(latest)]))
    print(json.dumps(res["metrics"], indent=1, default=str))
    return res

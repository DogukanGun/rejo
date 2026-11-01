"""Regression evals for the thesis loop.

  golden   build a thesis per golden question; check evidence depth, entity coverage,
           citation hygiene and falsifier count. A question that passed last time and fails
           now exits 1 (the regression gate, as in dragonfly-brain's evals).
  replay   blind replay: build with an evidence cutoff N days ago, then check which
           claims *after* the cutoff hit the thesis's falsifiers. No hindsight: retrieval
           never sees post-cutoff claims.

    uv run python -m rejo.evals golden
    uv run python -m rejo.evals replay --days 14 --only hbm-2027
    uv run python -m rejo.evals verify --arm C   (claim verification vs hand labels: rejo/evals/verify.py)
    uv run python -m rejo.evals links            (supply-link precision vs hand labels: rejo/evals/links.py)
Reports land in data/evals/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from rejo.db import Claim, Entity, Falsifier, ThesisClaim, session
from rejo.thesis import build
from rejo.thesis.monitor import metric_hit, text_candidate, TEXT_MATCH

GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text())
OUT = Path("data/evals")


async def golden(only: str | None) -> dict:
    results = {}
    for g in GOLDEN:
        if only and g["id"] != only:
            continue
        t = await build.build(g["question"])
        async with session() as s:
            support = (await s.scalars(select(ThesisClaim.claim_id).where(ThesisClaim.thesis_id == t.id, ThesisClaim.role == "support"))).all()
            claim_ents = set()
            for c in (await s.scalars(select(Claim).where(Claim.id.in_(support)))).all():
                claim_ents |= set(c.entity_ids)
            names = set((await s.scalars(select(Entity.name).where(Entity.id.in_(claim_ents)))).all()) if claim_ents else set()
            n_fals = len((await s.scalars(select(Falsifier.id).where(Falsifier.thesis_id == t.id))).all())
        checks = {
            "built": t.status != "failed",
            "support_depth": len(support) >= g["min_support"],
            "entities_covered": all(e in names for e in g["expect_entities"]),
            "falsifiers": n_fals >= 3,
            "citations_clean": not [p for p in (t.body or {}).get("citation_problems", []) if p.startswith("invalid")],
            "audit_not_unsupported": ((t.body or {}).get("audit") or {}).get("verdict") != "unsupported",
        }
        results[g["id"]] = {"thesis_id": t.id, "pass": all(checks.values()), "checks": checks,
                            "n_support": len(support), "confidence": t.confidence}
        print(f"{g['id']:<18} {'PASS' if results[g['id']]['pass'] else 'FAIL'} {checks}")
    return results


async def replay(days: int, only: str | None) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    results = {}
    for g in GOLDEN:
        if only and g["id"] != only:
            continue
        t = await build.build(g["question"], as_of=cutoff, audit=False)
        async with session() as s:
            fals = (await s.scalars(select(Falsifier).where(Falsifier.thesis_id == t.id))).all()
            later = (await s.scalars(select(Claim).where(Claim.as_of > cutoff, Claim.decision != "discard"))).all()
            hits = []
            for c in later:
                for f in fals:
                    if metric_hit(c, f) or text_candidate(c, f) >= TEXT_MATCH:
                        hits.append({"falsifier": f.description, "effect": f.effect, "claim_id": c.id, "claim": c.text, "as_of": str(c.as_of)})
        results[g["id"]] = {"thesis_id": t.id, "cutoff": str(cutoff), "status": t.status, "later_claims": len(later),
                            "falsifier_hits": hits[:20], "n_hits": len(hits)}
        print(f"{g['id']:<18} cutoff {cutoff}: {len(hits)} falsifier hit(s) in {len(later)} later claims")
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["golden", "replay", "verify", "links"])
    ap.add_argument("--only")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--arm", choices=["A", "B", "C"], default="C")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.mode == "links":
        from rejo.evals import links as links_eval

        links_eval.main()
        return
    if a.mode == "verify":
        from rejo.evals import verify as verify_eval

        verify_eval.main(a.arm, a.limit)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    res = asyncio.run(golden(a.only) if a.mode == "golden" else replay(a.days, a.only))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    prev = sorted(OUT.glob(f"{a.mode}-*.json"))
    (OUT / f"{a.mode}-{stamp}.json").write_text(json.dumps(res, indent=1, default=str))
    if a.mode == "golden" and prev:
        before = json.loads(prev[-1].read_text())
        regressed = [k for k, v in res.items() if not v["pass"] and before.get(k, {}).get("pass")]
        if regressed:
            print(f"REGRESSION: {regressed}")
            sys.exit(1)


if __name__ == "__main__":
    main()

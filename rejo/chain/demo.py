"""One-shot setup for the blockchain demo, run on the server:

    python -m rejo.chain.demo prepare                 # map, entities, logos, news sources, today's on-chain claims
    python -m rejo.chain.demo theses --email <admin>  # the demo theses, owned by that user's company

Same steps as the page's Refresh map / Publish metrics / Write demo theses buttons, without needing a browser session."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from sqlalchemy import func, select


async def prepare() -> dict:
    from rejo.chain import aurora, entities, logos, mapper, publish, sources, top, universe

    out = {"seed": await universe.seed(), "top": await top.seed_top()}
    out["tradable"] = await universe.resolve_aurora(await aurora.tokens(force=True))
    out["oracle_edges"] = await mapper.oracle_edges()
    out["kamino_edges"] = await mapper.kamino_edges()
    out["entities"] = await entities.sync()
    lg = await logos.fetch_all()
    out["logos"] = {"total": lg["total"], "fetched": lg["ok"], "cached": lg["cached"], "missing": len(lg["missing"])}
    try:
        out["news_sources"] = await sources.ensure()
    except Exception as exc:   # feeds are a bonus; the demo works without them
        out["news_sources"] = f"error: {exc}"[:200]
    out["publish"] = await publish.run()
    return out


async def theses(email: str) -> list[dict]:
    from rejo.chain.routes import DEMO_QUESTIONS
    from rejo.db import Membership, User, session
    from rejo.thesis import build

    async with session() as s:
        u = await s.scalar(select(User).where(func.lower(User.email) == email.lower()))
        if u is None:
            raise SystemExit(f"no user {email}")
        m = await s.scalar(select(Membership).where(Membership.user_id == u.id))
    from rejo.db import Thesis

    out = []
    for q in DEMO_QUESTIONS:
        try:
            async with session() as s:   # already written once: a new version with the evidence added since
                prev = await s.scalar(select(Thesis).where(Thesis.question == q, Thesis.user_id == u.id, Thesis.superseded_by.is_(None))
                                      .order_by(Thesis.id.desc()).limit(1))
            if prev is not None:
                t = await build.revise(prev.id, extra="The blockchain dependency map (oracles, collateral, chains, issuers) is now "
                                                      "published as evidence; use it.", propose=False)
            else:
                t = await build.build(q, user_id=u.id, org_id=m.org_id if m else None, origin={"chain": True, "demo": True})
            out.append({"id": t.id, "status": t.status, "p": t.p, "title": t.title})
        except Exception as exc:   # one failed thesis must not stop the others
            out.append({"question": q, "error": f"{type(exc).__name__}: {exc}"[:300]})
        print(json.dumps(out[-1], default=str), flush=True)
    return out


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["prepare", "theses"])
    ap.add_argument("--email")
    a = ap.parse_args()
    if a.step == "prepare":
        print(json.dumps(asyncio.run(prepare()), indent=1, default=str))
    else:
        asyncio.run(theses(a.email or ""))


if __name__ == "__main__":
    main()

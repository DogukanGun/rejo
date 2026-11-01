"""Mind-change brief: ranks a kill-fact hit first, respects the time budget, and says 'nothing changed' honestly."""

from datetime import datetime, timedelta, timezone

from rejo.brief import rank
from rejo.db import (Claim, Entity, EntityLink, Falsifier, Item, Ripple, Source, Thesis, ThesisEvent, Watchlist,
                     WatchlistEntity, session)


async def _world():
    now = datetime.now(timezone.utc)
    d = now.date()
    async with session() as s:
        nv, hy = Entity(kind="company", name="NVIDIA", ticker="NVDA"), Entity(kind="company", name="SK hynix")
        s.add_all([nv, hy, Source(id="t:s", name="t", channel="Trade press", tier="A")])
        await s.flush()
        w = Watchlist(name="w")
        s.add(w)
        await s.flush()
        s.add(WatchlistEntity(watchlist_id=w.id, entity_id=nv.id))
        it = Item(content_hash="h", source_id="t:s", title="t", body="b", url="u", published_at=now)
        s.add(it)
        await s.flush()
        claims = []
        for i in range(8):
            c = Claim(item_id=it.id, source_id="t:s", text=f"HBM prices up {i}", quote="q", quote_start=0, entity_ids=[hy.id],
                      as_of=d, evidence_class="factual", valid_from=d, score=80, decision="act", status="verified")
            s.add(c)
            claims.append(c)
        t = Thesis(question="q", title="HBM tight", claim="c", status="active", p=0.4, p_prior=0.5)
        s.add(t)
        await s.flush()
        f = Falsifier(thesis_id=t.id, description="HBM prices fall", entity_ids=[nv.id], status="triggered")
        lk = EntityLink(src=hy.id, dst=nv.id, kind="supplier_of", weight=0.9, origin="seed")
        s.add_all([f, lk])
        await s.flush()
        s.add(ThesisEvent(thesis_id=t.id, falsifier_id=f.id, claim_id=claims[0].id, kind="kill_risk", match="metric"))
        for c in claims:
            s.add(Ripple(claim_id=c.id, from_entity=hy.id, to_entity=nv.id, link_id=lk.id, sign=-1, strength=0.7, explanation="x"))
        await s.commit()
    return now


async def test_brief_ranks_and_budgets():
    now = await _world()
    b = await rank.build(budget_min=2, since=now - timedelta(hours=1))
    assert b["items"], b
    assert b["items"][0]["kind"] == "kill_fact"
    assert sum(i["seconds"] for i in b["items"]) <= 120
    assert "held back" in b["summary"]  # 8 ripples + kill fact cannot fit in 2 minutes
    assert sum(1 for i in b["items"] if i["kind"] == "ripple") <= 2  # diversity cap per target
    await rank.feedback(b["items"][1]["id"], "noise")
    empty = await rank.build(budget_min=10, since=datetime.now(timezone.utc) + timedelta(minutes=1))
    assert empty["items"] == [] and "Nothing material" in empty["summary"]

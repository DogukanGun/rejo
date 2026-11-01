"""Industries and the lens: every sub-industry maps once, the lens scopes endpoints, extraction picks fairly across
sectors, and the old AI layers backfill into the AI-infrastructure value chain."""

from datetime import date, datetime, timezone

import httpx

from rejo.api.app import app
from rejo.db import Claim, Entity, EntityLink, Item, Source, session
from rejo.industry import backfill, chains


def test_taxonomy_is_consistent():
    seen: dict[str, str] = {}
    for ind in chains.INDUSTRIES:
        for sub, stage in ind.subs.items():
            assert sub not in seen, f"{sub} in {seen.get(sub)} and {ind.slug}"
            seen[sub] = ind.slug
            assert stage in ind.stages
    assert chains.industry_of("Health Care", "Biotechnology").slug == "pharma-biotech"
    assert chains.stage_of("Energy", "Oil & Gas Refining & Marketing") == "Refining & marketing"
    assert chains.industry_of("Energy", "Something new").slug == "oil-gas"           # sector fallback
    assert set(chains.LAYER_STAGE.values()) <= set(chains.BY_SLUG["ai-infrastructure"].stages)


async def _world():
    async with session() as s:
        lly = Entity(kind="company", name="Eli Lilly", ticker="LLY", sector="Health Care", sub_industry="Pharmaceuticals", in_universe=True)
        xom = Entity(kind="company", name="Exxon Mobil", ticker="XOM", sector="Energy", sub_industry="Integrated Oil & Gas", in_universe=True)
        slb = Entity(kind="company", name="SLB", ticker="SLB", sector="Energy", sub_industry="Oil & Gas Equipment & Services", in_universe=True)
        nv = Entity(kind="company", name="NVIDIA", ticker="NVDA", sector="Information Technology", sub_industry="Semiconductors", in_universe=True)
        src = Source(id="t:s", name="Wire", channel="Trade press", tier="B")
        s.add_all([lly, xom, slb, nv, src])
        await s.flush()
        s.add(EntityLink(src=slb.id, dst=xom.id, kind="supplier_of", weight=0.6, origin="seed", note="oilfield services"))
        it = Item(content_hash="h", source_id="t:s", title="t", body="b", url="u", published_at=datetime.now(timezone.utc))
        s.add(it)
        await s.flush()
        for e, txt, layers in ((lly, "Lilly raised guidance", []), (xom, "Exxon production rose", []), (nv, "NVIDIA HBM demand", ["L2"])):
            s.add(Claim(item_id=it.id, source_id="t:s", text=txt, quote=txt, quote_start=0, entity_ids=[e.id], as_of=date.today(),
                        evidence_class="factual", valid_from=date.today(), layers=layers, decision="act", score=80))
        await s.commit()
        return lly.id, xom.id, slb.id, nv.id


async def test_backfill_and_lens_scoping():
    lly, xom, slb, nv = await _world()
    await backfill.run()
    async with session() as s:
        e = await s.get(Entity, xom)
        assert e.industry == "oil-gas" and e.stage == "Integrated"
        nvc = (await s.execute(Claim.__table__.select().where(Claim.entity_ids.contains([nv])))).mappings().one()
        assert nvc["stage"] == "Chips" and "ai-infrastructure" in nvc["industries"] and "Information Technology" in nvc["sectors"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        oil = "ind:oil-gas"
        u = (await c.get(f"/universe?lens={oil}")).json()
        assert {r["ticker"] for r in u} == {"XOM", "SLB"}
        cl = (await c.get(f"/claims?lens={oil}")).json()
        assert [x["text"] for x in cl["items"]] == ["Exxon production rose"]
        g = (await c.get(f"/supply-chain?lens={oil}")).json()
        assert {n["label"] for n in g["nodes"]} == {"XOM", "SLB"} and g["stages"][0] == "Upstream E&P"
        assert (await c.get("/universe?lens=all")).json().__len__() == 4
        # the stored lens applies when the request carries none (background jobs, the brief)
        r = await c.put("/prefs/lens", json={"industries": ["pharma-biotech"]})
        assert r.json()["lens"]["n_companies"] == 1
        assert [x["ticker"] for x in (await c.get("/universe")).json()] == ["LLY"]
        assert (await c.put("/prefs/lens", json={"industries": ["nope"]})).status_code == 400


async def test_pick_is_fair_across_sectors(monkeypatch):
    from rejo.evidence import extract

    async with session() as s:
        s.add_all([Source(id="a:1", name="AI feed", channel="Trade press", tier="A", themes=["ai_stack"]),
                   Source(id="h:1", name="Pharma feed", channel="Trade press", tier="C", sector="Health Care"),
                   Source(id="e:1", name="Energy feed", channel="Trade press", tier="C", sector="Energy")])
        await s.flush()
        now = datetime.now(timezone.utc)
        for sid, n in (("a:1", 30), ("h:1", 5), ("e:1", 5)):
            for k in range(n):
                s.add(Item(content_hash=f"{sid}{k}", source_id=sid, title=f"{sid} {k}", body="b", url=f"u{sid}{k}", published_at=now))
        await s.commit()
    picked = await extract._pick(9)
    async with session() as s:
        srcs = [(await s.get(Item, i)).source_id for i in picked]
    # The tier-A AI feed would take all nine on priority alone; round-robin gives each lane three.
    assert srcs.count("h:1") == 3 and srcs.count("e:1") == 3 and srcs.count("a:1") == 3

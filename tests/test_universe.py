"""Universe: names and aliases, duplicate folding, the market-wide gate, same-story dedup, logo fallback, quant news window."""

from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from rejo.api.app import app
from rejo.db import Claim, Entity, EntityAlias, Item, Source, session
from rejo.evidence.extract import Gate, story
from rejo.universe import build


def test_names_and_aliases():
    assert build.clean_name("Eli Lilly and Company") == "Eli Lilly"
    assert build.clean_name("The Walt Disney Company") == "Walt Disney"
    a = build.aliases_for({"ticker": "LLY", "name": "Lilly (Eli)", "aliases": []})
    assert {"eli lilly", "lly", "lilly"} <= a
    low = build.aliases_for({"ticker": "LOW", "name": "Lowe's Companies", "aliases": []})
    assert "low" not in low  # an English word is never a ticker alias


async def test_upsert_folds_extracted_duplicate():
    async with session() as s:
        dup = Entity(kind="org", name="JPM")
        s.add_all([dup, Source(id="t:s", name="t", channel="Trade press", tier="B")])
        await s.flush()
        s.add(EntityAlias(alias="jpm", entity_id=dup.id, rule="extracted"))
        it = Item(content_hash="h", source_id="t:s", title="t", body="b", url="u", published_at=datetime.now(timezone.utc))
        s.add(it)
        await s.flush()
        s.add(Claim(item_id=it.id, source_id="t:s", text="JPM raised its NII outlook", quote="q", quote_start=0,
                    entity_ids=[dup.id], as_of=date.today(), evidence_class="factual", valid_from=date.today()))
        await s.commit()
        dup_id = dup.id
    st = await build.upsert([{"ticker": "JPM", "name": "JPMorgan Chase & Co.", "sector": "Financials", "sub_industry": "Diversified Banks",
                              "cik": "19617", "country": "United States", "indices": ["S&P 500"], "aliases": []}])
    assert st["created"] == 1 and st.get("merged") == 1
    async with session() as s:
        e = await s.scalar(select(Entity).where(Entity.ticker == "JPM"))
        assert e.in_universe and e.sector == "Financials" and e.name == "JPMorgan Chase"
        assert await s.get(Entity, dup_id) is None
        c = await s.scalar(select(Claim))
        assert c.entity_ids == [e.id]
        assert await s.scalar(select(EntityAlias.entity_id).where(EntityAlias.alias == "jp morgan")) == e.id


def _src(channel, v2=True, sector=None):
    return Source(id=f"x:{channel}", name=channel, channel=channel, tier="B", sector=sector, themes=[], extra={"v2": v2})


def _it(title, body="", kind="headline"):
    return Item(content_hash=title, source_id="x", title=title, body=body, url="u", kind=kind, published_at=datetime.now(timezone.utc))


def test_market_gate():
    g = Gate(["eli lilly", "lilly", "exxonmobil", "exxon"])
    press = _src("Trade press")
    assert g(_it("Eli Lilly raises 2026 revenue guidance on Zepbound demand"), press)
    assert not g(_it("Ten tips for a better garden this autumn"), press)                 # no company, no finance term
    assert not g(_it("Exxon sponsors a local marathon"), press)                           # company, but nothing investable
    assert g(_it("FDA approves new obesity drug", kind="regulation"), _src("Regulators"))  # primary record passes
    assert g(_it("トヨタ自動車、北米で増産"), _src("Company news (local)"))                    # home-language feed passes
    legacy = Source(id="x:old", name="old", channel="Trade press", tier="B", themes=["ai_stack"], extra={})
    assert g(_it("Nvidia GPU demand lifts datacenter capex"), legacy)                      # AI-stack sources keep their gate


def test_story_signature_ignores_outlet():
    a = story("Eli Lilly wins FDA approval for new weight-loss pill - Reuters")
    b = story("Eli Lilly wins FDA approval for new weight-loss pill | CNBC")
    assert a == b and len(a.split()) >= 4


async def test_logo_falls_back_to_monogram(monkeypatch, tmp_path):
    from rejo.universe import logos

    monkeypatch.setattr(logos, "ROOT", tmp_path)  # no cached file: the API must draw a monogram
    async with session() as s:
        e = Entity(kind="company", name="Acme Robotics", ticker="ACMR", sector="Industrials", in_universe=True)
        s.add(e)
        await s.commit()
        eid = e.id
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get(f"/logo/entity/{eid}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg") and b"ACMR" in r.content


async def test_old_quarter_is_context_not_news():
    from rejo.quant import derive, publish

    async with session() as s:
        s.add(Entity(kind="company", name="Oldco", ticker="OLDC"))
        await s.commit()
    end, filed = date.today() - timedelta(days=120), (date.today() - timedelta(days=90)).isoformat()
    series = {"revenue": {"unit": "USD", "quarters": {end.isoformat(): {"value": 5e9, "filed": filed, "accn": "a", "fiscal": "FY Q1"}}}}
    new = await publish.store_quarters("OLDC", series, derive.derive({"revenue": {end.isoformat(): 5e9}}), "sec-xbrl", cik=1)
    async with session() as s:
        cs = (await s.scalars(select(Claim).where(Claim.id.in_(new)))).all()
    assert cs and all(c.decision == "monitor" for c in cs)

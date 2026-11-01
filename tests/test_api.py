"""API contract tests over the scripted end-to-end fixture (same data as test_loop)."""

import httpx

from rejo import llm
from rejo.api.app import app
from rejo.evidence import extract, score
from rejo.store.ingest import store_items
from rejo.thesis import build
from tests.test_loop import DOC1, DOC2, DOC3, FakeLLM, _item, _source


async def _seed():
    llm.set_backend(FakeLLM())
    await _source()
    await store_items("t:trendforce", [_item(*DOC1, 3), _item(*DOC2, 2), _item(*DOC3, 1)])
    await extract.extract_pending()
    await score.score_pending()
    return await build.build("Will HBM stay supply-constrained through 2027?")


async def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_radar_claims_search_graph():
    try:
        t = await _seed()
        async with await _client() as c:
            r = (await c.get("/radar", params={"window": 7, "min_sources": 1})).json()
            names = [x["name"] for x in r["items"]]
            assert "High Bandwidth Memory" in names
            hbm = r["items"][names.index("High Bandwidth Memory")]
            assert hbm["n"] == 4 and len(hbm["spark"]) == 30 and hbm["velocity"] is None  # no baseline -> "new"
            assert hbm["theses"] and hbm["theses"][0]["id"] == t.id

            page1 = (await c.get("/claims", params={"limit": 2, "sort": "date"})).json()
            assert page1["total"] == 4 and len(page1["items"]) == 2 and page1["next_cursor"]
            assert sum(f["n"] for f in page1["facets"]["decision"]) == 4
            page2 = (await c.get("/claims", params={"limit": 2, "sort": "date", "cursor": page1["next_cursor"]})).json()
            assert not {x["id"] for x in page1["items"]} & {x["id"] for x in page2["items"]}

            cid = page1["items"][0]["id"]
            d = (await c.get(f"/claims/{cid}")).json()
            assert d["quote"][:20].lower() in d["excerpt"]["quote"].lower() and "prior" in d["score_parts"]

            s = (await c.get("/search", params={"q": "hbm"})).json()
            assert s["entities"][0]["name"] == "High Bandwidth Memory" and s["theses"]

            e = (await c.get(f"/entities/{hbm['id']}")).json()
            assert e["totals"]["n"] == 4 and any(m["key"].startswith("hbm_contract_price") for m in e["metrics"])

            g = (await c.get(f"/theses/{t.id}/graph")).json()
            kinds = {n["kind"] for n in g["nodes"]}
            assert {"thesis", "claim", "entity", "source", "falsifier", "step"} <= kinds
            ids = {n["id"] for n in g["nodes"]}
            assert all(e_["source"] in ids and e_["target"] in ids for e_ in g["edges"])

            assert (await c.get("/ops/spend", params={"days": 3})).json()["days"][-1]["total"] > 0
    finally:
        llm.set_backend(None)

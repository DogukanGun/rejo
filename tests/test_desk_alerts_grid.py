"""Desk ranking, saved-search alerts, and grid fill over the scripted fixture."""

from datetime import timedelta

import httpx
from sqlalchemy import select

from rejo import llm, realtime
from rejo.api.app import app
from rejo.api.routers.grid import CellAnswer
from rejo.db import AlertHit, Thesis, session
from rejo.evidence import extract, score
from rejo.store.ingest import store_items
from rejo.thesis import build, monitor
from tests.test_loop import DOC1, DOC2, DOC3, NOW, FakeLLM, _item, _source


class GridLLM(FakeLLM):
    def _structured(self, model, user, output):
        if output is CellAnswer:
            ids = [int(x) for x in __import__("re").findall(r"^#(\d+) \|", user, __import__("re").M)]
            # cite one real id and one invented id: the invented one must be dropped
            return CellAnswer(answer="HBM contract prices rose 12% QoQ", claim_ids=ids[:1] + [999999], confirmed=False)
        return super()._structured(model, user, output)


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _seed():
    await _source()
    await store_items("t:trendforce", [_item(*DOC1, 3), _item(*DOC2, 2)])
    await extract.extract_pending()
    await score.score_pending()
    t = await build.build("Will HBM stay supply-constrained through 2027?")
    async with session() as s:
        (await s.get(Thesis, t.id)).as_of = (NOW - timedelta(days=1)).date()
        await s.commit()
    return t


async def test_desk_ranks_kill_fact_first_and_alerts_fire_and_grid_cites():
    llm.set_backend(GridLLM())
    try:
        t = await _seed()
        async with _client() as c:
            wl = (await c.post("/watchlists", json={"name": "Memory", "entity_ids": []})).json()["id"]
            hbm = (await c.get("/search", params={"q": "hbm"})).json()["entities"][0]["id"]
            await c.post(f"/watchlists/{wl}/entities/{hbm}")
            # An alert on act/investigate HBM claims, created now: must NOT fire on history.
            sid = (await c.post("/searches", json={"name": "HBM moves", "params": {"entity": str(hbm)}, "alert": True})).json()["id"]
            assert await realtime.evaluate_alerts() == 0

            # Contradicting evidence arrives -> falsifier fires, alert fires.
            await store_items("t:trendforce", [_item(*DOC3, 0)])
            await extract.extract_pending()
            await score.score_pending()
            assert await realtime.evaluate_alerts() == 1
            await monitor.run(judge=False)
            async with session() as s:
                assert (await s.scalars(select(AlertHit))).one().search_id == sid
            alerts = (await c.get("/alerts")).json()
            assert alerts[0]["search"] == "HBM moves" and not alerts[0]["read"]
            await c.post("/alerts/read", json={"search_id": sid})
            assert (await c.get("/alerts", params={"unread_only": True})).json() == []

            d = (await c.get("/desk", params={"hours": 24 * 7})).json()
            assert d["feed"], "feed should not be empty"
            top = d["feed"][0]
            assert top["band"] == 100 and "kill fact" in top["why"].lower()
            assert all(x["band"] <= top["band"] for x in d["feed"])
            assert d["inbox"]["new"] and d["inbox"]["new"][0]["id"] == t.id
            assert any(k["state"] == "triggered" for k in d["kill_facts"])

            g = (await c.post("/grids", json={"name": "Memory grid", "watchlist_id": wl,
                                              "questions": [{"q": "contract price", "metric": "hbm_contract_price_qoq"},
                                                            {"q": "unrelated zebra question"}]})).json()["id"]
            st = (await c.post(f"/grids/{g}/fill", params={"use_llm": True})).json()
            assert st["cells"] == 2 and st["with_evidence"] == 1 and st["llm"] == 1
            grid = (await c.get(f"/grids/{g}")).json()
            cell = grid["cells"][f"{hbm}:0"]
            assert cell["answered_by"] == "llm" and cell["claims"] and all(x["id"] != 999999 for x in cell["claims"])
            assert grid["cells"][f"{hbm}:1"]["claims"] == []

            it = (await c.get(f"/items/{cell['claims'][0]['item']['id']}")).json()
            span = next(x for x in it["claims"] if x["claim_id"] == cell["claims"][0]["id"])
            # The span offsets point at the claim's verbatim quote in the item text (what the viewer highlights).
            assert it["text"][span["start"]:span["end"]].lower() == cell["claims"][0]["quote"].lower()
    finally:
        llm.set_backend(None)

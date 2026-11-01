from datetime import datetime, timedelta, timezone

import httpx
import respx

from rejo.config import settings
from rejo.fetchers import x_grok


@respx.mock
async def test_only_verified_posts_survive(monkeypatch):
    monkeypatch.setattr(settings(), "xai_api_key", "k")
    respx.post(x_grok.XAI_URL).mock(return_value=httpx.Response(200, json={
        "output_text": "summary we ignore",
        "citations": ["https://x.com/dylan522p/status/111", "https://x.com/dylan522p/status/222",
                      "https://x.com/someoneelse/status/333", "https://semianalysis.com/not-a-post"],
        "usage": {"input_tokens": 900, "output_tokens": 50},
    }))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    respx.get(url__regex=r".*tweet-result\?id=111.*").mock(return_value=httpx.Response(200, json={
        "__typename": "Tweet", "id_str": "111", "text": "HBM4 contract prices up again", "created_at": now,
        "user": {"screen_name": "dylan522p"}, "entities": {}}))
    respx.get(url__regex=r".*tweet-result\?id=222.*").mock(return_value=httpx.Response(404, text=""))  # hallucinated
    respx.get(url__regex=r".*tweet-result\?id=333.*").mock(return_value=httpx.Response(200, json={
        "__typename": "Tweet", "id_str": "333", "text": "off-list", "created_at": now, "user": {"screen_name": "someoneelse"}}))
    async with httpx.AsyncClient() as c:
        out, usage = await x_grok.fetch_group(c, ["dylan522p", "BenBajarin"], datetime.now(timezone.utc) - timedelta(days=2))
    assert [i.external_id for i in out["dylan522p"]] == ["111"]
    assert out["dylan522p"][0].body == "HBM4 contract prices up again"
    assert usage["cited"] == 3 and usage["dropped_unverified"] == 2


def test_cadence():
    now = datetime.now(timezone.utc)
    assert x_grok.due("A", False, now - timedelta(hours=13), now)
    assert not x_grok.due("X", True, now - timedelta(days=2), now)
    assert x_grok.due("X", True, None, now)


@respx.mock
async def test_twitterapi_pages_and_filters(monkeypatch):
    from rejo.fetchers import x_twitterapi

    monkeypatch.setattr(settings(), "twitterapi_key", "k")
    t = lambda i, who: {"id": str(i), "text": f"post {i} about HBM", "createdAt": "Mon Oct 12 07:00:30 +0000 2026",
                        "author": {"userName": who}, "url": f"https://x.com/{who}/status/{i}"}
    route = respx.get(x_twitterapi.URL)
    route.side_effect = [
        httpx.Response(200, json={"tweets": [t(1, "dylan522p"), t(2, "stranger")], "has_next_page": True, "next_cursor": "c2"}),
        httpx.Response(200, json={"tweets": [t(3, "BenBajarin")], "has_next_page": False}),
    ]
    async with httpx.AsyncClient() as c:
        out, usage = await x_twitterapi.fetch_group(c, ["dylan522p", "BenBajarin"], datetime.now(timezone.utc) - timedelta(days=1))
    assert [i.external_id for i in out["dylan522p"]] == ["1"] and [i.external_id for i in out["benbajarin"]] == ["3"]
    assert usage["calls"] == 2 and usage["tweets"] == 2
    q = route.calls[0].request.url.params["query"]
    assert "from:dylan522p OR from:BenBajarin" in q and "since_time:" in q

"""Supply-chain research: receipts are verified by code, a shared supplier is one entity, documents only yield names
that are really in them, junk names are dropped, and research spend is booked on its own ledger."""

import httpx
from sqlalchemy import func, select

from rejo import llm
from rejo.db import Entity, EntityLink, SupplyRelation, session
from rejo.supplychain import agent, run, sources, verify
from rejo.supplychain.categories import canonical


def test_verification_needs_the_supplier_on_the_page():
    page = "Hershey signs long-term agreement with Barry Callebaut to supply chocolate and cocoa products."
    assert verify.check(page, "Barry Callebaut Group", "The Hershey Company")[0]
    assert not verify.check(page, "Cargill", "The Hershey Company")[0]                     # not on the page
    assert not verify.check("Barry Callebaut reported results. " + "x " * 600 + "Hershey", "Barry Callebaut", "Hershey")[0]
    assert verify.check("Our suppliers: Acme Corrugated Box Co.", "Acme Corrugated Box Co.", "Hershey", own_document=True)[0]
    assert verify.own_domain("https://www.pepsico.com/docs/list.pdf", "pepsico.com")
    assert not verify.own_domain("https://www.fooddive.com/x", "pepsico.com")


def test_names_and_categories():
    assert run._bad_name("Channahon, IL (USA)") and run._bad_name("N/A") and not run._bad_name("Barry Callebaut")
    assert canonical("pulp & paper packaging") == "Packaging"
    assert canonical(None, None, "https://x.com/2024-global-palm-supplier-list.pdf") == "Raw materials & ingredients"
    assert canonical("co-packer for snacks") == "Co-manufacturing"


def _resp(payload: dict, cost: float):
    import json

    return {"output": [{"content": [{"type": "output_text", "text": "```json\n" + json.dumps(payload) + "\n```"}]}],
            "usage": {"cost_in_usd_ticks": int(cost * llm.TICKS_PER_USD)}}


class PlanLLM:
    async def structured(self, *, model, system, user, output, effort, max_tokens):
        if output is agent.Plan:
            return agent.Plan(categories=[agent.Category(category="cocoa", hint="cocoa processors")]), 0.001
        if output is agent.DocRead:
            # One real name, one invented: only the real one may survive.
            return agent.DocRead(is_supplier_list=True, category="packaging",
                                 suppliers=[agent.ListedSupplier(name="Acme Corrugated Box Co."), agent.ListedSupplier(name="Imaginary Paper Ltd")]), 0.001
        raise AssertionError(output)


async def test_research_end_to_end(monkeypatch):
    async with session() as s:
        hsy = Entity(kind="company", name="The Hershey Company", ticker="HSY", in_universe=True, domain="thehersheycompany.com",
                     sector="Consumer Staples", sub_industry="Packaged Foods & Meats")
        mdlz = Entity(kind="company", name="Mondelez International", ticker="MDLZ", in_universe=True, domain="mondelezinternational.com")
        s.add_all([hsy, mdlz])
        await s.commit()
        hid, mid = hsy.id, mdlz.id

    pages = {
        "https://news.example/bc": "Hershey signs agreement with Barry Callebaut to supply chocolate.",
        "https://news.example/bc-mdlz": "Mondelez extends its supply agreement with Barry Callebaut for cocoa.",
        "https://news.example/wrong": "Cargill reports quarterly earnings.",
        "https://www.thehersheycompany.com/suppliers.pdf": "Pulp and paper suppliers 2024: Acme Corrugated Box Co. Hart Industries",
    }

    async def fake_fetch(client, url):
        return pages.get(url)

    calls = {"n": 0}

    async def fake_search(client, prompt, max_searches=12):
        calls["n"] += 1
        await llm.book("research_search", 0.1)
        buyer = "Mondelez" if "Mondelez" in prompt else "Hershey"
        url = "https://news.example/bc-mdlz" if buyer == "Mondelez" else "https://news.example/bc"
        rels = [agent.Found(company="Barry Callebaut", country="Switzerland", category="cocoa", what="chocolate", url=url, quote="..."),
                agent.Found(company="Cargill", url="https://news.example/wrong", quote="...")]
        docs = [agent.Doc(url="https://www.thehersheycompany.com/suppliers.pdf", title="Pulp & paper supplier list")] if buyer == "Hershey" else []
        return agent.SearchOut(relations=rels if "LIST" not in prompt else [], documents=docs), 0.1, []

    async def no_report(client, cik):
        return None

    monkeypatch.setattr(sources, "fetch_text", fake_fetch)
    monkeypatch.setattr(sources, "annual_report", no_report)
    monkeypatch.setattr(agent, "web_search", fake_search)
    monkeypatch.setattr(run, "_tier2", lambda eid: _noop())
    llm.set_backend(PlanLLM())
    try:
        before_app = await llm.spent_today("llm")
        await run.research(hid)
        await run.research(mid)
        assert await llm.spent_today("llm") == before_app        # research never spends the app budget
        assert await llm.spent_today("research") > 0
    finally:
        llm.set_backend(None)
    async with session() as s:
        bc = (await s.scalars(select(Entity).where(Entity.name == "Barry Callebaut"))).all()
        assert len(bc) == 1 and not bc[0].in_universe and bc[0].country == "Switzerland"   # one entity for both buyers
        rels = {(r.buyer_id, (await s.get(Entity, r.supplier_id)).name): r.status for r in (await s.scalars(select(SupplyRelation))).all()}
        assert rels[(hid, "Barry Callebaut")] == "verified" and rels[(mid, "Barry Callebaut")] == "verified"
        assert rels[(hid, "Cargill")] == "unverified"                     # its page never names Hershey's supply
        assert rels[(hid, "Acme Corrugated Box Co.")] == "verified"      # from Hershey's own list
        assert (hid, "Imaginary Paper Ltd") not in rels                    # not in the document: dropped
        links = await s.scalar(select(func.count()).select_from(EntityLink).where(EntityLink.origin == "research"))
        assert links >= 3


async def _noop():
    return None


async def test_research_budget_stops(monkeypatch):
    from rejo.config import settings

    monkeypatch.setattr(settings(), "research_daily_budget_usd", 0.05)
    await llm.book("research_search", 0.06)
    async with httpx.AsyncClient() as c:
        try:
            await agent.web_search(c, "anything")
            raise AssertionError("should have stopped")
        except llm.BudgetExceeded:
            pass

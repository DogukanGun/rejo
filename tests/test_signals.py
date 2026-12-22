"""Company signals: SEC XML parsing, rules at their thresholds, idempotent publishing, no model spend, and the API."""

import io
import zipfile
from datetime import date, timedelta

import httpx
import pytest
import respx
from sqlalchemy import func, select

from rejo import llm
from rejo.db import (Claim, CompanySignal, Entity, Falsifier, InsiderTrade, Item, Note, Officer, Pillar, SignalFiling, Spend, Thesis, ThesisEvent,
                     Watchlist, WatchlistEntity, session)
from rejo.signals import SOURCE, backfill, edgar, parse, publish, rules

TODAY = date.today()


def owner_xml(cik="111", name="Doe Jane Q", officer=1, director=0, title="Chief Executive Officer"):
    return f"""<reportingOwner><reportingOwnerId><rptOwnerCik>000{cik}</rptOwnerCik><rptOwnerName>{name}</rptOwnerName></reportingOwnerId>
    <reportingOwnerAddress><rptOwnerStreet1>1 SECRET HOME LANE</rptOwnerStreet1><rptOwnerCity>HIDDENTOWN</rptOwnerCity></reportingOwnerAddress>
    <reportingOwnerRelationship><isDirector>{director}</isDirector><isOfficer>{officer}</isOfficer><officerTitle>{title}</officerTitle>
    </reportingOwnerRelationship></reportingOwner>"""


def line_xml(code="P", shares=1000, price=200, acq="A", after=5000, day=None, nature="D", note=""):
    return f"""<nonDerivativeTransaction><securityTitle><value>Common</value></securityTitle><transactionDate><value>{day or TODAY}</value></transactionDate>
    <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding><transactionAmounts>
    <transactionShares><value>{shares}</value></transactionShares><transactionPricePerShare><value>{price}</value></transactionPricePerShare>
    <transactionAcquiredDisposedCode><value>{acq}</value></transactionAcquiredDisposedCode></transactionAmounts>
    <postTransactionAmounts><sharesOwnedFollowingTransaction><value>{after}</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
    <ownershipNature><directOrIndirectOwnership><value>{nature}</value></directOrIndirectOwnership>
    <natureOfOwnership><value>{note}</value></natureOfOwnership></ownershipNature></nonDerivativeTransaction>"""


def form4(*lines, owners=None, issuer=1045810, plan=0, form="4", original=""):
    o = f"<dateOfOriginalSubmission>{original}</dateOfOriginalSubmission>" if original else ""
    return f"""<?xml version="1.0"?><ownershipDocument><documentType>{form}</documentType>{o}<issuer><issuerCik>{issuer:010d}</issuerCik></issuer>
    {owners or owner_xml()}<aff10b5One>{plan}</aff10b5One><nonDerivativeTable>{''.join(lines)}</nonDerivativeTable></ownershipDocument>"""


def stake_xml(issuer=1045810, holder="Activist Capital LP", holder_cik="999", form="SCHEDULE 13D", pct="7.5"):
    return f"""<edgarSubmission xmlns="http://www.sec.gov/edgar/schedule13D"><headerData><submissionType>{form}</submissionType></headerData><formData>
    <coverPageHeader><dateOfEvent>11/02/2026</dateOfEvent><issuerInfo><issuerCIK>{issuer:010d}</issuerCIK><issuerName>TARGET INC</issuerName></issuerInfo></coverPageHeader>
    <reportingPersons><reportingPersonInfo><reportingPersonCIK>{holder_cik}</reportingPersonCIK><reportingPersonName>{holder}</reportingPersonName>
    <percentOfClass>{pct}</percentOfClass></reportingPersonInfo></reportingPersons>
    <items1To7><item4><transactionPurpose>To seek board seats.</transactionPurpose></item4></items1To7></formData></edgarSubmission>"""


def t(code="P", value=200_000.0, filed=TODAY, owner=1, role="Chief Executive Officer", plan=False, insider=True, acc=None, shares=1000.0,
      held=5000.0, acquired=None):
    return rules.T(acc or f"{owner}-{filed}-{code}", filed, filed, code, shares, value, held, plan, code in "PMA" if acquired is None else acquired,
                   owner, f"Person {owner}", role, insider, "https://sec/x")


def kinds(trades):
    return [g.kind for g in rules.insider_signals(1, "Acme", trades)]


# ------------------------------------------------------------------ parsing
def test_form4_totals_and_no_private_data():
    o = parse.ownership(form4(line_xml("S", 100, 10, "D", 900), line_xml("S", 50, 11, "D", 850), line_xml("G", 10, 0, "D", 300, nature="I", note="By Spouse")))
    assert (o.issuer_cik, o.form, len(o.trades)) == (1045810, "4", 3)
    assert o.held_after == 850 + 300           # the last balance of each account, summed
    assert o.owner.name == "Jane Q Doe" and o.owner.cik == "111"
    assert not any(x in repr(o) for x in ("SECRET", "HIDDENTOWN", "Spouse", "spouse"))


def test_joint_filing_is_the_officers_trade_once():
    o = parse.ownership(form4(line_xml(), owners=owner_xml("5", "BIG FUND LP", 0, 0, "") + owner_xml("6", "SMITH JOHN JR", 0, 1, "")))
    assert o.owner.cik == "6" and o.owner.name == "John Smith JR" and o.owners[0].name == "BIG FUND LP" and len(o.trades) == 1


def test_not_an_ownership_document():
    with pytest.raises(ValueError):
        parse.ownership("<html><body>no</body></html>")


def test_form144_and_stakes():
    p = parse.planned("""<edgarSubmission xmlns="u"><headerData><filerInfo><filer><filerCredentials><cik>0000000111</cik></filerCredentials></filer></filerInfo></headerData>
    <formData><issuerInfo><issuerCik>0001045810</issuerCik><nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>Jane Doe</nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>
    <relationshipsToIssuer><relationshipToIssuer>Officer</relationshipToIssuer></relationshipsToIssuer></issuerInfo><securitiesInformation>
    <noOfUnitsSold>1000</noOfUnitsSold><aggregateMarketValue>25000000.00</aggregateMarketValue><approxSaleDate>11/19/2026</approxSaleDate></securitiesInformation>
    <noticeSignature><planAdoptionDates><planAdoptionDate>05/22/2026</planAdoptionDate></planAdoptionDates></noticeSignature></formData></edgarSubmission>""")
    assert p.plan_10b5_1 and p.value == 25e6 and p.day == date(2026, 11, 19) and p.owner_cik == "111"
    k = parse.stake(stake_xml())
    assert k.issuer_cik == 1045810 and k.percent == 7.5 and k.holders == [("Activist Capital LP", 999)]


def test_8k_item_text_and_meaning():
    body = ("Item 5.02 Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of "
            "Certain Officers. On November 1, 2026, the Chief Financial Officer notified the company of a decision to resign effective December 1. "
            "Item 9.01 Financial Statements and Exhibits. (d) Exhibits SIGNATURES Pursuant to")
    x = parse.item_text(body, "5.02")
    assert x.startswith("On November 1") and "Exhibits" not in x
    g = rules.item_signal(1, "Acme", "5.02", x, TODAY, "u", "a")
    assert g.severity == 3 and "departure" in g.title
    sev = lambda x: rules.item_signal(1, "Acme", "5.02", x, TODAY, "u", "a").severity  # noqa: E731
    assert sev("The Principal Accounting Officer resigned. The Chief Financial Officer thanked the team.") == 2
    assert sev("The board appointed Ann Lee as General Counsel, reporting to the Chief Executive Officer.") == 1
    assert sev("The board reinstated Ann Lee as President and Chief Executive Officer.") == 3
    assert rules.item_signal(1, "Acme", "5.02", "The committee approved the 2027 bonus plan for named executive staff.", TODAY, "u", "a").severity == 1
    assert "departure" in rules.item_signal(1, "Acme", "5.02", "A director decided not to stand for re-election in 2027.", TODAY, "u", "a").title


def test_chief_is_the_company_not_a_division():
    for role in ("Chief Executive Officer", "President and CEO", "Chairman and CEO", "EVP, Chief Financial Officer", "CEO & President", "CEO, Founder", "EVP & CFO"):
        assert rules.is_chief(role), role
    for role in ("Co-President; CEO CIB", "CEO, Consumer Banking", "Former CEO", "Chief Legal Officer", "Director", ""):
        assert not rules.is_chief(role), role


# ------------------------------------------------------------------ rules at their thresholds
def test_exec_buy_threshold_plan_and_role():
    assert kinds([t(value=100_000)]) == ["exec_buy"]
    assert kinds([t(value=99_999)]) == []
    assert kinds([t(plan=True)]) == []
    assert kinds([t(role="General Counsel")]) == []
    assert kinds([t(insider=False)]) == []          # a fund that owns 10% is not an insider buying


def test_pay_is_never_a_signal():
    assert kinds([t(code=c, value=50e6) for c in ("A", "M", "F", "G")]) == []


def test_cluster_needs_three_people_in_the_window():
    d = TODAY
    three = [t(owner=i, role="Director", value=20_000, filed=d - timedelta(days=9 * i)) for i in (1, 2, 3)]
    assert kinds(three) == ["cluster_buy"]
    assert kinds(three[:2]) == []
    assert kinds([t(owner=1, role="Director", value=20_000, filed=d - timedelta(days=i), acc=str(i)) for i in range(3)]) == []   # one person thrice
    assert kinds([t(owner=i, role="Director", value=9_999, filed=d - timedelta(days=i)) for i in (1, 2, 3)]) == []
    assert kinds([t(owner=i, role="Director", value=20_000, filed=d - timedelta(days=16 * i)) for i in (1, 2, 3)]) == []
    four = [*three, t(owner=4, role="Director", value=20_000, filed=d - timedelta(days=1))]
    assert kinds(four) == ["cluster_buy"]           # the same cluster is announced once


def test_unusual_sale_fraction_plan_and_net_of_exercise():
    sale = dict(code="S", value=5e6, role="Director")
    assert kinds([t(**sale, shares=2000, held=5000)]) == ["unusual_sale"]       # 29%
    assert kinds([t(**sale, shares=1000, held=5000)]) == []                     # 17%
    assert kinds([t(**sale, shares=2000, held=5000, plan=True)]) == []
    assert kinds([t(code="S", value=999_999, role="Director", shares=2000, held=5000)]) == []
    assert kinds([t(code="M", shares=2000, held=5000, acc="x"), t(**sale, shares=2000, held=5000, acc="x")]) == []   # exercise and sell


def test_unusual_sale_against_own_history():
    hist = [t(code="S", value=1e6, shares=10, held=1e6, filed=TODAY - timedelta(days=60 * i), acc=f"h{i}") for i in (1, 2, 3)]
    big = t(code="S", value=10e6, shares=100, held=1e6, acc="big")
    g = rules.insider_signals(1, "Acme", [*hist, big])
    assert [x.kind for x in g] == ["unusual_sale"] and g[0].meta["multiple"] == 10 and g[0].severity == 3
    assert kinds([*hist[:2], big]) == []            # two earlier sales are not a habit


def test_a_sale_split_over_several_filings_is_one_sale():
    """A form holds 30 lines; each part lists only some accounts (seen with a real founder: '63% of the holding' was 1%)."""
    parts = [t(code="S", value=6e6, shares=20_000, held=12_000, acc=f"p{i}") for i in (1, 2, 3)]
    known = t(code="F", shares=10, held=9_000_000, filed=TODAY - timedelta(days=90), acc="known")
    assert kinds([known, *parts]) == []
    g = rules.insider_signals(1, "Acme", parts)          # nothing else known: one signal for the whole sale
    assert len(g) == 1 and g[0].value == 18e6


def test_plan_lines_do_not_count_as_discretionary():
    assert kinds([t(code="S", value=9e6, shares=3000, held=100, plan=True, acc="a"), t(code="S", value=5e5, shares=100, held=100, acc="b")]) == []


def test_class_b_counts_as_holding_and_remarks_give_only_the_title():
    x = form4(line_xml("S", 100, 10, "D", 900), owners=owner_xml(title="See Remarks below.")).replace(
        "</nonDerivativeTable>", "</nonDerivativeTable><derivativeTable><derivativeHolding><securityTitle><value>Class B Common Stock</value></securityTitle>"
        "<postTransactionAmounts><sharesOwnedFollowingTransaction><value>5000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>"
        "</derivativeHolding><derivativeHolding><securityTitle><value>Stock Option (right to buy Class B Common)</value></securityTitle>"
        "<postTransactionAmounts><sharesOwnedFollowingTransaction><value>777</value></sharesOwnedFollowingTransaction></postTransactionAmounts>"
        "</derivativeHolding></derivativeTable><remarks>Moved to 5 Hidden Road. President and Chief Executive Officer</remarks>")
    o = parse.ownership(x)
    assert o.held_after == 5900 and o.owner.role == "Chief Executive Officer" and "Hidden" not in repr(o)


def test_stake_subject_and_holder():
    f = lambda st, sector=None: rules.stake_signal(1, "NVIDIA", 1045810, sector, st, TODAY, "u", "a")  # noqa: E731
    assert f(parse.stake(stake_xml())).kind == "new_13d"
    assert f(parse.stake(stake_xml(form="SCHEDULE 13D/A"))) is None and f(parse.stake(stake_xml(form="SCHEDULE 13G"))) is None
    took = parse.stake(stake_xml(issuer=42, holder="NVIDIA CORP", holder_cik="0001045810", form="SCHEDULE 13G"))
    assert f(took).kind == "stake_taken" and f(took, "Financials") is None
    assert f(parse.stake(stake_xml(issuer=42))) is None   # about neither


# ------------------------------------------------------------------ the pipeline
async def company(**kw):
    async with session() as s:
        e = Entity(**{"kind": "company", "name": "NVIDIA", "ticker": "NVDA", "cik": "1045810", "in_universe": True, "country": "United States", **kw})
        s.add(e)
        await s.commit()
        return e.id


def submissions(rows):
    """rows: (accession, form, doc, items)"""
    z = TODAY.isoformat()
    return {"filings": {"recent": {"accessionNumber": [r[0] for r in rows], "form": [r[1] for r in rows], "primaryDocument": [r[2] for r in rows],
                                   "items": [r[3] for r in rows], "filingDate": [z] * len(rows), "acceptanceDateTime": [f"{z}T10:00:00.000Z"] * len(rows)}}}


def mock(rows, docs):
    respx.get("https://data.sec.gov/submissions/CIK0001045810.json").mock(return_value=httpx.Response(200, json=submissions(rows)))
    for (acc, _, doc, _), body in zip(rows, docs, strict=True):
        u = f"https://www.sec.gov/Archives/edgar/data/1045810/{acc.replace('-', '')}/{doc.split('/')[-1]}"
        respx.get(u).mock(return_value=body if isinstance(body, httpx.Response) else httpx.Response(200, text=body))


class NoLLM:
    """Counts instead of only raising: the callers swallow model errors."""

    def __init__(self):
        self.calls = 0

    def __getattr__(self, name):
        async def call(*a, **k):
            self.calls += 1
            raise AssertionError("signals must not call a model")
        return call


async def count(m):
    async with session() as s:
        return await s.scalar(select(func.count()).select_from(m))


@respx.mock
async def test_sync_publishes_once_without_any_model_call():
    eid = await company()
    rows = [("a-1", "4", "xslF345X06/f.xml", ""), ("a-2", "SCHEDULE 13D", "xslSCHEDULE_13D_X01/primary_doc.xml", ""), ("a-3", "8-K", "k.htm", "5.02,9.01"),
            ("a-4", "10-Q", "q.htm", ""), ("a-5", "4", "xslF345X06/bad.xml", ""), ("a-6", "4", "xslF345X06/other.xml", "")]
    docs = [form4(line_xml("P", 1000, 200, "A")), stake_xml(), "<p>Item 5.02 The Chief Executive Officer resigned on November 1, 2026 to pursue other interests elsewhere.</p>",
            "", "<broken", form4(line_xml("P", 9000, 200, "A"), issuer=77)]
    mock(rows, docs)
    # A live thesis that these claims match closely: by company, words and metric. Text alone must not reach the model.
    async with session() as s:
        th = Thesis(question="q", title="t", claim="NVIDIA insiders buy", status="active", p=0.6, p_prior=0.6, as_of=TODAY - timedelta(days=30))
        s.add(th)
        await s.flush()
        s.add(Pillar(thesis_id=th.id, idx=0, text="Jane Doe Chief Executive Officer bought NVIDIA shares on the open market", p_prior=0.6, p=0.6, entity_ids=[eid]))
        s.add(Falsifier(thesis_id=th.id, description="Jane Doe Chief Executive Officer bought NVIDIA shares on the open market", entities=["NVIDIA"],
                        entity_ids=[eid], effect="revise"))
        s.add(Falsifier(thesis_id=th.id, description="A purchase", entities=["NVIDIA"], entity_ids=[eid], metric="insider_buy", comparator=">",
                        threshold=100_000.0, effect="strengthen"))
        s.add(Note(kind="entity", key=f"entity:{eid}", entity_id=eid, path="x.md"))
        await s.commit()
    spy = NoLLM()
    llm.set_backend(spy)
    try:
        r = await edgar.sync()
        assert r["signals"] == 3 and r["filings"] == {"ok": 4, "error": 1}
        async with session() as s:
            sig = {g.kind: g for g in (await s.scalars(select(CompanySignal))).all()}
            assert set(sig) == {"exec_buy", "new_13d", "exec_change"}
            assert await s.scalar(select(func.count()).select_from(InsiderTrade)) == 1   # the other issuer's trade is not ours
            c = await s.get(Claim, sig["exec_buy"].claim_id)
            it = await s.get(Item, c.item_id)
            assert it.body[c.quote_start:c.quote_start + len(c.quote)] == c.quote and it.extract_status == "skipped"
            assert (c.decision, c.direction, c.status, c.metric, c.value) == ("monitor", None, "verified", "insider_buy", 200_000.0)
            assert c.entity_ids == [eid] and c.source_id == SOURCE and sig["exec_change"].claim_id is None
            for x in (it.body, it.title, str(it.meta), sig["exec_buy"].detail):
                assert "SECRET" not in x and "HIDDENTOWN" not in x
        assert (await edgar.sync())["signals"] == 0                # idempotent
        assert await count(Claim) == 2 and await count(CompanySignal) == 3
        # The realtime path that sees these claims spends nothing either.
        from rejo.beliefs.update import apply
        from rejo.notes import dirty
        from rejo.thesis import monitor

        async with session() as s:
            ids = (await s.scalars(select(Claim.id))).all()
        await monitor.run(judge=True)
        assert (await apply(list(ids), judge=True))["candidates"] == 0 and await dirty.claims(list(ids)) == 0
        assert spy.calls == 0 and await count(Spend) == 0
        async with session() as s:
            ev = (await s.scalars(select(ThesisEvent))).all()
        assert [e.match for e in ev] == ["metric"]      # kill facts still fire, by number only
    finally:
        llm.set_backend(None)


@respx.mock
async def test_failed_download_is_retried():
    await company()
    rows = [("a-1", "4", "xslF345X06/f.xml", "")]
    mock(rows, [httpx.Response(404)])
    assert (await edgar.sync())["filings"] == {"retry": 1} and await count(SignalFiling) == 0
    respx.reset()
    mock(rows, [form4(line_xml())])
    assert (await edgar.sync())["signals"] == 1


@respx.mock
@pytest.mark.parametrize("form,doc,body", [("SCHEDULE 13D", "xsl/primary_doc.xml", stake_xml()), ("4", "xsl/f.xml", form4(line_xml()))])
async def test_a_crash_while_publishing_loses_nothing(monkeypatch, form, doc, body):
    await company()
    rows = [("a-1", form, doc, "")]
    mock(rows, [body])
    real, boom = publish.store, {"left": 1}

    async def store(sigs, **k):
        if sigs and boom["left"]:
            boom["left"] -= 1
            raise RuntimeError("killed")
        return await real(sigs, **k)

    monkeypatch.setattr(publish, "store", store)
    assert (await edgar.sync())["filings"] == {"failed_companies": 1} and await count(CompanySignal) == 0
    assert (await edgar.sync())["signals"] == 1 and await count(CompanySignal) == 1


async def test_amendment_replaces_instead_of_doubling():
    eid = await company()
    y = TODAY - timedelta(days=3)
    async with session() as s:
        await edgar.store_ownership(s, eid, parse.ownership(form4(line_xml(shares=100), line_xml("S", 10, 5, "D"))), "orig", y, "u")
        await edgar.store_ownership(s, eid, parse.ownership(form4(line_xml(shares=120), form="4/A", original=str(y))), "amend", TODAY, "u")
        await s.commit()
        live = (await s.execute(select(InsiderTrade.accession, InsiderTrade.code, InsiderTrade.shares).where(InsiderTrade.superseded.is_(False)))).all()
    assert sorted(live) == [("amend", "P", 120.0), ("orig", "S", 10.0)]


async def test_old_filing_does_not_bring_back_an_old_title():
    eid = await company()
    async with session() as s:
        await edgar.upsert_officer(s, eid, parse.Owner("1", "Jane Doe", "CEO", True, True), TODAY)
        await edgar.upsert_officer(s, eid, parse.Owner("1", "Jane Doe", "VP", True, False), TODAY - timedelta(days=400))
        await s.commit()
        o = await s.scalar(select(Officer))
    assert o.role == "CEO" and o.first_seen == TODAY - timedelta(days=400) and o.last_seen == TODAY


async def test_share_classes_file_once():
    a = await company(name="Alphabet", ticker="GOOGL", cik="1652044")
    await company(name="Alphabet C", ticker="GOOG", cik="1652044")
    assert [c.entity_id for c in await edgar.companies()] == [a]


async def test_old_signals_are_kept_without_claims():
    eid = await company()
    g = rules.Signal("exec_buy", eid, TODAY - timedelta(days=200), "Old purchase.", 2, "u", "k1", value=1e6, accession="x")
    assert len(await publish.store([g])) == 1 and await count(Claim) == 0


def test_dataset_reader_skips_addresses_and_other_companies():
    def tsv(cols, *rows):
        return "\n".join("\t".join(r) for r in (cols, *rows)) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SUBMISSION.tsv", tsv(("ACCESSION_NUMBER", "FILING_DATE", "DATE_OF_ORIG_SUB", "DOCUMENT_TYPE", "ISSUERCIK", "AFF10B5ONE"),
                                         ("a", "30-SEP-2026", "", "4", "0001045810", "1"), ("b", "30-SEP-2026", "", "4", "0000000002", "0")))
        z.writestr("REPORTINGOWNER.tsv", tsv(("ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE", "RPTOWNER_STREET1"),
                                             ("a", "0000000111", "Doe Jane", "Officer", "CEO", "1 SECRET HOME LANE")))
        h = ("ACCESSION_NUMBER", "SECURITY_TITLE", "SHRS_OWND_FOLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP", "NATURE_OF_OWNERSHIP")
        z.writestr("DERIV_HOLDING.tsv", "ACCESSION_NUMBER\n")
        z.writestr("DERIV_TRANS.tsv", "ACCESSION_NUMBER\n")
        z.writestr("NONDERIV_HOLDING.tsv", tsv(h, ("a", "Common", "40", "I", "By Trust")))
        z.writestr("NONDERIV_TRANS.tsv", tsv((*h, "NONDERIV_TRANS_SK", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"),
                                             ("a", "Common", "90", "D", "", "2", "29-SEP-2026", "S", "10", "5", "D"),
                                             ("a", "Common", "100", "D", "", "1", "29-SEP-2026", "S", "20", "5", "D")))
    out = backfill.read(buf.getvalue(), {1045810})
    o = out["a"]["o"]
    assert list(out) == ["a"] and o.plan_10b5_1 and [x.shares for x in o.trades] == [20, 10] and o.held_after == 130
    assert "SECRET" not in repr(out) and "Trust" not in repr(out)


# ------------------------------------------------------------------ surfaces
async def api_client():
    from rejo.api.app import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_api_inbox_and_brief_follow_the_watchlist():
    a = await company(name="Alphabet", ticker="GOOGL", cik="1652044")
    b = await company(name="Alphabet C", ticker="GOOG", cik="1652044")
    x = await company(name="Other", ticker="OTH", cik="5")
    await publish.store([rules.Signal("new_13d", e, TODAY, f"Fund disclosed 7% of {e}.", 3, "u", f"k{e}", value=7.0, accession="x") for e in (a, x)])
    async with session() as s:
        mine, theirs = Watchlist(name="m", user_id=0), Watchlist(name="t", user_id=99)
        s.add_all([mine, theirs])
        await s.flush()
        s.add(WatchlistEntity(watchlist_id=mine.id, entity_id=b))     # the other share class
        await s.commit()
        mid, tid = mine.id, theirs.id
    async with await api_client() as c:
        assert (await c.get("/signals")).json()["total"] == 2
        assert [i["entity"]["ticker"] for i in (await c.get(f"/signals?watchlist={mid}")).json()["items"]] == ["GOOGL"]
        assert (await c.get(f"/signals?watchlist={tid}")).status_code == 404
        assert len((await c.get(f"/entities/{b}/signals")).json()["signals"]) == 1
        assert (await c.get("/entities/99999/signals")).status_code == 404
    from datetime import UTC, datetime

    from rejo.brief import rank as brief
    from rejo.inbox import rank as inbox

    it = [i for i in await inbox.items() if i["kind"] == "signal"]
    assert len(it) == 1 and it[0]["open"].startswith("claim:")
    br = [i for i in await brief.candidates(datetime.now(UTC) - timedelta(days=1)) if i["kind"] == "signal"]
    assert len(br) == 1 and br[0]["seconds"] == 25


# ------------------------------------------------------------------ EDGAR fetcher fixes this relies on
def test_main_document_is_not_mistaken_for_an_exhibit():
    from rejo.fetchers.apis import _EXHIBIT, _XBRL_PAGE

    for main in ("exc-20261101.htm", "fedex20261101.htm", "nvda-20261122.htm", "rtx-20261101.htm", "d123456d8k.htm"):
        assert not _EXHIBIT.search(main) and not _XBRL_PAGE.match(main), main
    for ex in ("a-ex991.htm", "d12345dex991.htm", "exhibit99-1.htm", "ex-99.htm"):
        assert _EXHIBIT.search(ex), ex
    assert _XBRL_PAGE.match("r1.htm")

"""Living notes: dirty marking, hourly debounce, receipt verification, no-op rewrites, Markdown round trip, CAG context."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from rejo import llm
from rejo.db import Claim, Entity, EntityLink, Item, Note, NoteVersion, Source, session
from rejo.notes import context, dirty, render, run, store
from rejo.notes.schema import CompanyNoteOut, EdgeNoteOut, Line, Number


class NotesLLM:
    def __init__(self, ids: list[int]):
        self.ids, self.prompts = ids, []

    async def structured(self, *, model, system, user, output, effort, max_tokens):
        self.prompts.append((output.__name__, user))
        if output is CompanyNoteOut:
            return CompanyNoteOut(
                headline="Acme margins expand", what_it_is="Acme makes memory.",
                current_story=[Line(text="Gross margin rose to 61%.", claim_ids=[self.ids[0]]),
                               Line(text="An invented, uncited sentence.", claim_ids=[]),
                               Line(text="Cites a claim it was never shown.", claim_ids=[999999])],
                key_numbers=[Number(label="Gross margin", value="61%", claim_id=self.ids[0]),
                             Number(label="Wrong number", value="99%", claim_id=self.ids[0])],
                open_questions=["Will pricing hold?"]), 0.001
        return EdgeNoteOut(headline="Acme supplies Bolt with HBM", current_state=[Line(text="Acme ships HBM to Bolt.", claim_ids=[self.ids[1]])],
                           dependency="Bolt depends on Acme for HBM", who_depends="B_on_A",
                           break_or_strengthen=["Bolt qualifies a second supplier"]), 0.001


async def _world():
    async with session() as s:
        a = Entity(kind="company", name="Acme Memory", ticker="ACME", sector="Information Technology", in_universe=True, market_cap=5e10)
        b = Entity(kind="company", name="Bolt Compute", ticker="BOLT", sector="Information Technology", in_universe=True, market_cap=9e10)
        s.add_all([a, b, Source(id="t:s", name="TrendForce", channel="Research houses", tier="A")])
        await s.flush()
        s.add(EntityLink(src=a.id, dst=b.id, kind="supplier_of", weight=0.8, origin="seed", note="HBM"))
        it = Item(content_hash="h", source_id="t:s", title="t", body="b", url="u", published_at=datetime.now(timezone.utc))
        s.add(it)
        await s.flush()
        c1 = Claim(item_id=it.id, source_id="t:s", text="Acme gross margin rose to 61% in Q3.", quote="gross margin rose to 61%",
                   quote_start=0, entity_ids=[a.id], metric="gross_margin", value=0.61, unit="ratio", as_of=date.today(),
                   evidence_class="factual", valid_from=date.today(), score=80, decision="act", status="verified")
        c2 = Claim(item_id=it.id, source_id="t:s", text="Acme ships HBM3E to Bolt Compute.", quote="ships HBM3E to Bolt",
                   quote_start=0, entity_ids=[a.id, b.id], as_of=date.today(), evidence_class="factual", valid_from=date.today(),
                   score=75, decision="act", status="verified")
        s.add_all([c1, c2])
        await s.commit()
        return a.id, b.id, c1.id, c2.id


async def test_seed_verify_debounce_and_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    a, b, c1, c2 = await _world()
    fake = NotesLLM([c1, c2])
    llm.set_backend(fake)
    try:
        rows = await store.ensure_all()
        assert rows == {"entity_notes_added": 2, "edge_notes_added": 1}
        r = await run.rebuild(max_notes=10)
        assert r["built"] == 3 and r["versions"] == 3
        async with session() as s:
            note = await s.scalar(select(Note).where(Note.kind == "entity", Note.entity_id == a))
            md = (tmp_path / "companies" / "ACME.md").read_text() if (tmp_path / "companies" / "ACME.md").exists() else open(note.path).read()
        # Receipts: the uncited sentence, the unknown claim id and the number its receipt does not contain are gone.
        assert "Gross margin rose to 61%" in md and "invented, uncited" not in md and "never shown" not in md
        assert "61%" in md and "99%" not in md
        meta = render.parse_front(md)
        assert meta["ticker"] == "ACME" and meta["version"] == 1
        # The edge note quotes the direction by name and is evidence-backed.
        async with session() as s:
            edge = await s.scalar(select(Note).where(Note.kind == "edge"))
        emd = open(edge.path).read()
        assert "Bolt Compute depends on Acme Memory" in emd and edge.basis == "evidence"

        # New evidence naming both companies dirties all three notes...
        assert await dirty.claims([c2]) == 3
        # ...but nothing is rebuilt within the hour (debounce).
        assert (await run.rebuild(max_notes=10))["built"] == 0
        async def an_hour_later():
            async with session() as s:
                await s.execute(Note.__table__.update().values(last_built_at=datetime.now(timezone.utc) - timedelta(hours=2), dirty=True))
                await s.commit()

        await an_hour_later()
        settle = await run.rebuild(max_notes=10)
        # Company notes now list the edge note's headline (it did not exist on their first write): a real change.
        assert settle["built"] == 3 and settle["versions"] == 2
        await an_hour_later()
        r = await run.rebuild(max_notes=10)
        # Same evidence, same (cached) answer: rebuilt, but no new version.
        assert r["built"] == 3 and r["versions"] == 0 and r["unchanged"] == 3
        async with session() as s:
            assert await s.scalar(select(func.count()).select_from(NoteVersion)) == 5
    finally:
        llm.set_backend(None)


async def test_context_for_prompt(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    a, b, c1, c2 = await _world()
    llm.set_backend(NotesLLM([c1, c2]))
    try:
        await store.ensure_all()
        await run.rebuild(max_notes=10)
        ctx = await context.for_entities([a, b])
        assert "# Acme Memory (ACME)" in ctx and "Acme Memory supplies Bolt Compute" in ctx
        assert not ctx.startswith("---")  # front matter is not sent to the model
    finally:
        llm.set_backend(None)


async def test_thesis_draft_receives_notes(tmp_path, monkeypatch):
    """The draft prompt carries the living notes (CAG) when notes exist for the planned entities."""
    from rejo.thesis import build

    monkeypatch.setattr(store, "ROOT", tmp_path)
    seen = {}

    async def fake_ctx(ids, **kw):
        seen["ids"] = ids
        return "# NOTE-MARKER"

    monkeypatch.setattr(build.notes_context, "for_entities", fake_ctx)
    from tests.test_loop import DOC1, DOC2, FakeLLM, _item, _source
    from rejo.evidence import extract, score
    from rejo.store.ingest import store_items

    fake = FakeLLM()
    llm.set_backend(fake)
    try:
        await _source()
        await store_items("t:trendforce", [_item(*DOC1, 3), _item(*DOC2, 2)])
        await extract.extract_pending()
        await score.score_pending()
        captured = []
        orig = fake._structured

        def spy(model, user, output):
            captured.append((output.__name__, user))
            return orig(model, user, output)

        fake._structured = spy
        await build.build("Will HBM stay supply-constrained through 2027?")
        draft_prompt = next(u for n, u in captured if n == "ThesisDraft")
        audit_prompt = next(u for n, u in captured if n == "Audit")
        assert "NOTE-MARKER" in draft_prompt and "NOTE-MARKER" in audit_prompt
    finally:
        llm.set_backend(None)

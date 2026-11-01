"""Write one note: gather the record, one cheap model call, verify every receipt, render, save a version.

Verification (the CAG consistency step): a sentence keeps only claim ids that were in the evidence given, and is
dropped if a factual section is left uncited; a key number is kept only if its value appears in (or equals) its
receipt. Nothing the model cannot back reaches the note."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select, text

from rejo import llm
from rejo.db import Claim, Entity, Note, Source, session
from rejo.notes import render, store
from rejo.notes.schema import CompanyNoteOut, EdgeNoteOut, Line

log = logging.getLogger("rejo.notes")

COMPANY_SYSTEM = """You maintain the living research note on one listed company for an investment research desk. \
You receive the previous note (if any), the evidence (numbered claims, newest first; reported financials and market \
expectations included) and the company's connections and theses. Write the note as it should read today: concise, \
specific, numbers over adjectives. Every sentence in current_story and what_changed must cite the claim ids that back \
it; key numbers must each come from exactly one claim and be written as that claim states them. what_changed lists \
only what is new versus the previous note. Do not use knowledge that is not in the evidence."""

EDGE_SYSTEM = """You maintain the living note on one connection between two companies (a supply relationship, a \
rivalry or a partnership) for an investment research desk. You receive the link facts (kind, strength, origin, price \
lead-lag), read-across events, evidence that names both companies, and each company's own note headline. Explain why \
the connection matters now: who depends on whom, what flows across it (products, pricing, capacity, share), and what \
would change it. Company A and company B are named in the input; who_depends must agree with your dependency \
sentence. Treat price co-movement as context, never as proof of a business link. Cite claim ids for every sentence in current_state and what_changed, and for every number anywhere. If no evidence \
names both companies, say so plainly and reason only from the link facts and each company's own record (cite it). \
Never invent numbers."""

_NUM = re.compile(r"-?\d[\d,]*\.?\d*")


def _nums(s: str) -> set[float]:
    out = set()
    for m in _NUM.findall(s or ""):
        try:
            out.add(round(float(m.replace(",", "")), 4))
        except ValueError:
            pass
    return out


def number_ok(value: str, c: Claim) -> bool:
    """The number shown must appear in its receipt's text or quote, or equal the stored value at some common scale."""
    want = _nums(value)
    if not want:
        return False
    have = _nums(c.text) | _nums(c.quote)
    if c.value is not None:
        for scale in (1, 100, 1e-3, 1e-6, 1e-9, 1e-12):
            have.add(round(c.value * scale, 4))
            have.add(round(c.value * scale, 1))
            have.add(round(c.value * scale, 2))
    return bool(want & have) or any(abs(w - h) <= 0.051 * max(abs(h), 1e-9) for w in want for h in have if h)


def _verify_lines(lines: list[Line], allowed: set[int], need_cite: bool, dropped: list[str]) -> list[Line]:
    out = []
    for l in lines:
        ids = [i for i in l.claim_ids if i in allowed]
        # Uncited descriptive sentences may stand in a structural note; an uncited number never does.
        if not ids and (need_cite or re.search(r"\d", l.text)):
            dropped.append(f"uncited: {l.text[:80]}")
            continue
        out.append(l.model_copy(update={"claim_ids": ids}))
    return out


def _verify_numbers(nums, by_id: dict, dropped: list[str]) -> list:
    keep = []
    for x in nums:
        if x.claim_id in by_id and number_ok(x.value, by_id[x.claim_id]):
            keep.append(x)
        else:
            dropped.append(f"number without receipt: {x.label} {x.value}")
    return keep


def _evidence_block(rows: list[tuple[Claim, Source]]) -> str:
    return "\n".join(f"#{c.id} | {c.as_of} | {src.name} (tier {src.tier or 'U'}) | {c.decision or '-'} | {c.text}"
                     + (f" [{c.metric}={c.value}{' ' + c.unit if c.unit else ''}]" if c.metric and c.value is not None else "")
                     for c, src in rows)


async def _claims(s, where: str, params: dict, since: datetime | None, limit: int) -> list[tuple[Claim, Source]]:
    """New-since-last-build first, then the strongest; reported numbers always included."""
    q = f"""SELECT c.id FROM claims c WHERE {where} AND c.superseded_by IS NULL AND c.status IS DISTINCT FROM 'unverified'
            AND coalesce(c.decision, '') <> 'discard' AND coalesce(c.metric_key, '') <> 'market_prob'
            ORDER BY (c.created_at > CAST(:since AS timestamptz)) DESC, (c.source_id IN ('rejo:sec-xbrl','rejo:market-data')) DESC,
                     coalesce(c.score, 0) DESC, c.as_of DESC LIMIT :lim"""
    ids = (await s.execute(text(q), {**params, "since": since or datetime(1970, 1, 1, tzinfo=timezone.utc), "lim": limit})).scalars().all()
    if not ids:
        return []
    rows = (await s.execute(select(Claim, Source).join(Source, Source.id == Claim.source_id).where(Claim.id.in_(ids)))).all()
    order = {i: k for k, i in enumerate(ids)}
    return sorted(rows, key=lambda r: order[r[0].id])


async def write_entity(note: Note) -> dict:
    async with session() as s:
        e = await s.get(Entity, note.entity_id)
        rows = await _claims(s, "c.entity_ids @> ARRAY[CAST(:e AS int)]", {"e": e.id}, note.last_built_at, 45)
        conns = (await s.execute(text("""SELECT n.headline, n.link_kind, ea.name a, eb.name b FROM notes n
            JOIN entities ea ON ea.id = n.src_id JOIN entities eb ON eb.id = n.dst_id
            WHERE n.kind = 'edge' AND (n.src_id = :e OR n.dst_id = :e) ORDER BY n.priority DESC LIMIT 8"""), {"e": e.id})).all()
        theses = (await s.execute(text("""SELECT DISTINCT t.id, t.title, t.p FROM theses t
            JOIN falsifiers f ON f.thesis_id = t.id WHERE :e = ANY(f.entity_ids) AND t.superseded_by IS NULL
            AND t.status IN ('active','needs_review')"""), {"e": e.id})).all()
    prev = await store.read(note.id)
    connections = [f"{a} {render.KIND_LABEL.get(k, k)} {b}" + (f": {h}" if h else "") for h, k, a, b in conns]
    thesis_lines = [f"#{tid} {title} ({round((p or 0) * 100)}%)" for tid, title, p in theses]
    user = (f"Company: {e.name} ({e.ticker or 'unlisted'}) · {e.sector or '?'} / {e.sub_industry or '?'} · {e.country or '?'}\n"
            f"Business summary (market data): {(e.meta or {}).get('summary', '')[:900]}\n\n"
            f"Connections: {'; '.join(connections) or 'none'}\nLive theses: {'; '.join(thesis_lines) or 'none'}\n\n"
            f"Previous note:\n{render.body_without_front(prev)[:3500] if prev else '(none: first version)'}\n\n"
            f"Evidence ({len(rows)} claims):\n" + llm.source_block(_evidence_block(rows), kind="claims"))
    out = await llm.structured(CompanyNoteOut, system=COMPANY_SYSTEM, user=user, tier="bulk", effort="low", max_tokens=2500)
    allowed = {c.id for c, _ in rows}
    by_id = {c.id: c for c, _ in rows}
    dropped: list[str] = []
    out = out.model_copy(update={
        "current_story": _verify_lines(out.current_story, allowed, True, dropped),
        "what_changed": _verify_lines(out.what_changed, allowed, True, dropped),
        "key_numbers": _verify_numbers(out.key_numbers, by_id, dropped),
    })
    async with session() as s:
        version = (await s.get(Note, note.id)).version + 1
    meta = {"kind": "company", "entity_id": e.id, "name": e.name, "ticker": e.ticker, "sector": e.sector,
            "version": version, "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "evidence": sorted(allowed)[:200]}
    md = render.company(meta, out, connections, thesis_lines)
    cited = {i for l in out.current_story + out.what_changed for i in l.claim_ids} | {x.claim_id for x in out.key_numbers}
    created = await store.save(note.id, md, out.headline, sorted(cited), [l.text for l in out.what_changed], basis="evidence" if rows else "structural")
    return {"note": note.key, "created": created, "evidence": len(rows), "dropped": dropped}


async def write_edge(note: Note) -> dict:
    async with session() as s:
        a, b = await s.get(Entity, note.src_id), await s.get(Entity, note.dst_id)
        rows = await _claims(s, "c.entity_ids @> ARRAY[CAST(:a AS int), CAST(:b AS int)]", {"a": a.id, "b": b.id}, note.last_built_at, 30)
        # Each company's own strongest record (reported numbers first), so the note can cite what it says about either side.
        own = [r for r in await _claims(s, "c.entity_ids @> ARRAY[CAST(:e AS int)]", {"e": a.id}, None, 8)
               + await _claims(s, "c.entity_ids @> ARRAY[CAST(:e AS int)]", {"e": b.id}, None, 8)
               if r[0].id not in {c.id for c, _ in rows}]
        link = (await s.execute(text("""SELECT kind, max(weight) w, string_agg(DISTINCT origin, ',') origin, string_agg(DISTINCT note, ' | ') note
            FROM entity_links WHERE ((src = :a AND dst = :b) OR (src = :b AND dst = :a)) AND kind = :k GROUP BY kind"""),
            {"a": a.id, "b": b.id, "k": note.link_kind})).first()
        ll = (await s.execute(text("""SELECT leader, follower, best_lag, corr, corr_lag0 FROM lead_lag
            WHERE (leader = :ta AND follower = :tb) OR (leader = :tb AND follower = :ta) LIMIT 1"""),
            {"ta": a.ticker or "", "tb": b.ticker or ""})).first()
        rip = (await s.execute(text("""SELECT r.created_at::date d, r.sign, r.explanation FROM ripples r
            WHERE (r.from_entity = :a AND r.to_entity = :b) OR (r.from_entity = :b AND r.to_entity = :a)
            ORDER BY r.created_at DESC LIMIT 8"""), {"a": a.id, "b": b.id})).all()
        heads = dict((await s.execute(text("SELECT entity_id, headline FROM notes WHERE kind='entity' AND entity_id IN (:a, :b)"),
                                      {"a": a.id, "b": b.id})).all())
    prev = await store.read(note.id)
    seen: dict[str, int] = {}
    for d, sg, ex in rip:  # the same read-across fires once per claim: show it once, with a count
        line = f"{d}: {'positive' if sg > 0 else 'negative' if sg < 0 else 'mixed'} for the receiver — {ex.split(' Link note:')[0]}"
        seen[line] = seen.get(line, 0) + 1
    ripples = [f"{k} (×{n})" if n > 1 else k for k, n in seen.items()]
    if not ll:
        lag = "not computed"
    elif abs(ll[3] or 0) < 0.15:  # noise: say so, or the writer will read a lead into it
        lag = f"no meaningful lead (best lag corr {ll[3]:.2f}); prices move together the same day (corr {ll[4]:.2f})"
    else:
        lag = f"{ll[0]} leads {ll[1]} by ~{ll[2]} trading day(s) (corr {ll[3]:.2f}; same-day corr {ll[4]:.2f})"
    facts = (f"Link: {a.name} {render.KIND_LABEL.get(note.link_kind, note.link_kind)} {b.name}; strength {link.w if link else '?'}; "
             f"origin {link.origin if link else '?'}; note: {(link.note if link else '') or '-'}\n"
             f"Sectors: {a.name} = {a.sector or '?'} / {a.sub_industry or '?'}; {b.name} = {b.sector or '?'} / {b.sub_industry or '?'}\n"
             f"Price lead-lag: {lag}\nRead-across events: {'; '.join(ripples) or 'none'}\n"
             f"{a.name} note headline: {heads.get(a.id) or '-'}\n{b.name} note headline: {heads.get(b.id) or '-'}")
    user = (f"Connection: A = {a.name} ({a.ticker or '-'}), B = {b.name} ({b.ticker or '-'}), kind {note.link_kind}\n{facts}\n\n"
            f"Previous note:\n{render.body_without_front(prev)[:3000] if prev else '(none: first version)'}\n\n"
            f"Evidence naming both ({len(rows)} claims):\n" + (llm.source_block(_evidence_block(rows), kind="claims") if rows else "(none)")
            + f"\n\nEach company's own record ({len(own)} claims; cite these for anything you say about one side):\n"
            + llm.source_block(_evidence_block(own), kind="claims"))
    out = await llm.structured(EdgeNoteOut, system=EDGE_SYSTEM, user=user, tier="bulk", effort="low", max_tokens=1800)
    allowed = {c.id for c, _ in rows + own}
    by_id = {c.id: c for c, _ in rows + own}
    dropped: list[str] = []
    basis = "evidence" if rows else "structural"
    out = out.model_copy(update={
        # A structural note may describe the link from its facts uncited; an evidence note must cite.
        "current_state": _verify_lines(out.current_state, allowed, bool(rows), dropped),
        "what_changed": _verify_lines(out.what_changed, allowed, True, dropped),
        "key_numbers": _verify_numbers(out.key_numbers, by_id, dropped),
    })
    async with session() as s:
        version = (await s.get(Note, note.id)).version + 1
    meta = {"kind": "edge", "link_kind": note.link_kind, "a_id": a.id, "a_name": a.name, "b_id": b.id, "b_name": b.name,
            "basis": basis, "version": version, "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "lead_lag": lag, "evidence": sorted(allowed)[:200]}
    md = render.edge(meta, out, ripples)
    cited = {i for l in out.current_state + out.what_changed for i in l.claim_ids} | {x.claim_id for x in out.key_numbers}
    created = await store.save(note.id, md, out.headline, sorted(cited), [l.text for l in out.what_changed], basis=basis)
    return {"note": note.key, "created": created, "evidence": len(rows), "basis": basis, "dropped": dropped}


async def write(note_id: int) -> dict:
    async with session() as s:
        n = await s.get(Note, note_id)
    return await (write_entity(n) if n.kind == "entity" else write_edge(n))

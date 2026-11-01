"""Bring an analyst's own thesis into the workspace: pasted text or a PDF / DOCX / Markdown / text file.

1. a structured read of the document: claim, stance, pillars, kill facts, outcome, horizon (the analyst's words);
2. the normal build finds evidence for and against it in rejo's corpus;
3. the analyst's claim, title and pillars are kept as written; rejo adds the evidence, the counter-evidence and the
   audit. The result is a private draft in the importer's workspace."""

from __future__ import annotations

import base64
import io
import re
import zipfile

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete

from rejo import llm
from rejo.db import Pillar, Thesis, session
from rejo.thesis.models import FalsifierSpec, PillarSpec

MAX_CHARS = 60_000

SYSTEM = """You read an analyst's investment thesis document and restate it faithfully as structured fields. Do not \
add views of your own and do not improve the argument: keep the analyst's claim, stance and the assumptions it rests \
on (pillars) in their terms. If the document states what would prove it wrong, put that in falsifiers. If it states \
what has to be true by a date for it to be right, put that in outcome. `question` is the research question the thesis \
answers, phrased so the evidence for and against it can be searched."""


class ThesisImport(BaseModel):
    title: str
    question: str
    claim: str = Field(description="the analyst's thesis in one or two sentences, in their terms")
    stance: str = Field(description="long | short | neutral")
    pillars: list[PillarSpec] = Field(default_factory=list)
    falsifiers: list[FalsifierSpec] = Field(default_factory=list)
    outcome: str | None = None
    resolution_metric: str | None = None
    horizon_months: int = 12


def text_of(filename: str | None, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        from rejo.harness.documents import _pdf_text

        out = _pdf_text(data) or ""
    elif name.endswith(".docx") or data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
        except (zipfile.BadZipFile, KeyError) as exc:
            raise HTTPException(400, "not a readable .docx file") from exc
        xml = re.sub(r"</w:p>", "\n", xml)
        out = re.sub(r"<[^>]+>", "", xml)
    else:
        out = data.decode("utf-8", "ignore")
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if len(out) < 80:
        raise HTTPException(400, "the document has too little text to read a thesis from")
    return out[:MAX_CHARS]


def decode(content_base64: str) -> bytes:
    try:
        return base64.b64decode(content_base64, validate=False)
    except ValueError as exc:
        raise HTTPException(400, "content_base64 is not base64") from exc


async def import_thesis(doc: str, *, user_id: int, filename: str | None = None, private: bool = False) -> Thesis:
    from rejo.beliefs.ledger import _prob
    from rejo.beliefs.update import clamp
    from rejo.evidence.metrics import canonical
    from rejo.thesis import build
    from rejo.thesis.retrieve import entity_ids

    parsed = await llm.structured(ThesisImport, system=SYSTEM, tier="reason", effort="low", max_tokens=4000,
                                  enforce_budget=False, user=llm.source_block(doc, kind="analyst thesis", file=filename or ""))
    context = (f"This is the analyst's own thesis, imported from {filename or 'pasted text'}. Keep its claim, stance and "
               f"pillars as the analyst wrote them; find the evidence for and against it, name the counter-evidence "
               f"honestly, and say where the evidence is missing.\n{parsed.model_dump_json(indent=1)}")
    t = await build.build(parsed.question, extra_context=context, author="me", user_id=user_id, private=private,
                          origin={"imported": True, "filename": filename, "chars": len(doc)})
    async with session() as s:
        t = await s.get(Thesis, t.id)
        if t.status == "failed":
            return t
        t.title, t.claim = parsed.title[:300], parsed.claim
        t.stance = parsed.stance if parsed.stance in ("long", "short", "neutral") else t.stance
        t.outcome = parsed.outcome or t.outcome
        t.resolution_metric = parsed.resolution_metric or t.resolution_metric
        t.status = "draft"
        if parsed.pillars:  # the analyst's assumptions, not the model's rewrite of them
            await s.execute(delete(Pillar).where(Pillar.thesis_id == t.id))
            for i, pl in enumerate(parsed.pillars[:6]):
                s.add(Pillar(thesis_id=t.id, idx=i, text=pl.text, p_prior=clamp(_prob(pl.p)), p=clamp(_prob(pl.p)),
                             entity_ids=await entity_ids(s, pl.entities),
                             metric_key=canonical(pl.metric)[0] if pl.metric else None))
        await s.commit()
        await s.refresh(t)
    return t

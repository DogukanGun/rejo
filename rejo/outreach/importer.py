"""Reach list in and out: `bundle` reads marketing/ (the CSVs and the drafted emails) into JSON on the operator's
machine; `load` upserts that JSON into the database. marketing/ is never deployed, so production imports from stdin."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from sqlalchemy import select

from rejo.config import settings
from rejo.db import OutreachMessage, Prospect, session
from rejo.outreach import CONSENT, EMAIL, slug, token

ROOT = Path(__file__).resolve().parents[2] / "marketing"


def _draft(path: Path) -> dict:
    md = path.read_text() if path.exists() else ""
    subj = re.search(r"\*\*Subject:\*\*\s*(.+)", md)
    body = re.search(r"```\n(.*?)\n```", md, re.S)
    facts_block = re.search(r"### Facts used[^\n]*\n(.*?)(?:\n### |\Z)", md, re.S)
    facts = []
    for line in (facts_block.group(1).splitlines() if facts_block else []):
        line = line.strip().lstrip("- ").strip()
        if not line:
            continue
        # "<fact> (e.g. <url>)": the url may itself contain brackets, so it runs to the last ")"
        m = re.match(r"(.*?)\s*\((?:e\.g\.\s*)?(https?://\S.*)\)\s*$", line)
        facts.append({"text": m.group(1).strip(), "url": m.group(2).strip()} if m else {"text": line, "url": None})
    text = body.group(1).strip() if body else ""
    sender = settings().sales_from.split("<")[-1].rstrip(">")
    text = text.replace("hello@investrejo.com", sender)   # the drafts predate the sales address; replies go to the sender
    text = text.replace("Dogukan Gundogan", "Doğukan Gündoğan")   # sign as the From name reads
    text = re.sub(r"\b(\w*s)'s\b", r"\1'", text)   # "Partners's" -> "Partners'"
    return {"subject": subj.group(1).strip() if subj else "", "body": text, "facts": facts}


def _base(firm: str) -> str:
    return re.sub(r"\s*\(.*$", "", firm).strip().lower()


def _holdings(rec: dict | None) -> dict:
    if not rec:
        return {"holdings": [], "holdings_basis": None}
    hs = [{k: h.get(k) for k in ("name", "ticker", "weight", "source")} for h in rec.get("holdings", [])][:25]
    basis = f"{rec.get('source_kind') or 'disclosure'} as of {rec['as_of']}" if rec.get("as_of") else rec.get("source_kind")
    return {"holdings": hs, "holdings_basis": basis}


def bundle(root: Path = ROOT) -> list[dict]:
    """The reach list as plain JSON rows: firm, contact, the firm-published inbox (if the country allows email), draft."""
    prospects = {r["firm"]: r for r in csv.DictReader(open(root / "prospects" / "europe-prospects.csv"))}
    held = {}
    for f in sorted((root / "prospects" / "holdings").glob("*.json")):
        for h in json.loads(f.read_text()):
            held[_base(h["firm"])] = h
    out = []
    for r in csv.DictReader(open(root / "outreach" / "emails.csv")):
        p = prospects.get(r["firm"], {})
        published = p.get("firm_published_channel") or r.get("channel") or ""
        found = EMAIL.search(published)
        email_ok = r["country"] not in CONSENT and found is not None
        d = _draft(root / "outreach" / r["file"])
        out.append({"slug": slug(r["firm"]), "firm": r["firm"], "country": r["country"], "city": p.get("city"),
                    "priority": r["priority"], "contact_name": r.get("to") or None, "contact_title": r.get("title") or None,
                    "email": found.group(0).lower() if email_ok else None, "language": r.get("language") or "en",
                    "hook": r.get("hook") or None, "hook_facts": d["facts"], "channel": "email" if email_ok else "linkedin",
                    "rule": p.get("outreach_rule"), "subject": d["subject"], "body": d["body"],
                    **_holdings(held.get(_base(r["firm"])))})
    return out + _extra_contacts(root, out)


def _extra_contacts(root: Path, rows: list[dict]) -> list[dict]:
    """More people at a firm (marketing/prospects/extra-contacts.csv): each gets their own row, page and greeting, and
    shares the firm's holdings, hook and draft. Named people are reached on LinkedIn, never by a guessed address."""
    path = root / "prospects" / "extra-contacts.csv"
    if not path.exists():
        return []
    base = {r["firm"]: r for r in rows}
    out = []
    for c in csv.DictReader(open(path)):
        b = base.get(c["firm"])
        if b is None or not c.get("name"):
            continue
        first = c["name"].replace("Dr. ", "").split()[0]
        body = b["body"]
        parts = body.split("\n\n", 1)
        if len(parts) == 2 and parts[0].rstrip().endswith(",") and len(parts[0]) < 80:   # greet this person, not the firm's first contact
            hi = f"Guten Tag {c['name']}," if b["language"] == "de" else f"Hi {first},"
            body = f"{hi}\n\n{parts[1]}"
        out.append({**b, "slug": f"{b['slug']}--{slug(c['name'])}"[:120], "contact_name": c["name"], "contact_title": c.get("role") or None,
                    "email": None, "channel": "linkedin", "body": body,
                    "notes": f"Contact source: {c.get('source', '')} ({c.get('confidence') or 'verify'})"})
    return out


async def load(rows: list[dict]) -> dict:
    """Upsert by firm slug. A prospect already contacted keeps its status and messages; a draft is refreshed."""
    made = updated = kept = 0
    async with session() as s:
        for r in rows:
            p = await s.scalar(select(Prospect).where(Prospect.slug == r["slug"]))
            if p is None:
                p = Prospect(slug=r["slug"], firm=r["firm"], page_token=token(), notes=r.get("notes") or "")
                s.add(p)
                made += 1
            elif p.status != "draft":
                if not p.notes and r.get("notes"):   # the contact's source, even after outreach started
                    p.notes = r["notes"]
                kept += 1
                continue
            else:
                updated += 1
                if not p.notes and r.get("notes"):
                    p.notes = r["notes"]
            for k in ("firm", "country", "city", "priority", "contact_name", "contact_title", "email", "language", "hook",
                      "hook_facts", "channel", "rule", "holdings_basis"):
                setattr(p, k, r.get(k))
            p.hook_facts = r.get("hook_facts") or []
            p.holdings = r.get("holdings") or []
            await s.flush()
            m = await s.scalar(select(OutreachMessage).where(OutreachMessage.prospect_id == p.id, OutreachMessage.kind == "first"))
            if m is None:
                s.add(OutreachMessage(prospect_id=p.id, kind="first", subject=r.get("subject") or "", body_md=r.get("body") or ""))
            elif m.status == "draft":
                m.subject, m.body_md = r.get("subject") or m.subject, r.get("body") or m.body_md
        await s.commit()
    return {"created": made, "updated": updated, "kept_contacted": kept}

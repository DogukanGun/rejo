"""Sales tool API: the admin's reach list, drafts and sends; the public personal page, its events and the opt-out; and
the Resend webhook (delivered / bounced / complained)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import html
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rejo.auth.routes import _ip, _limit, admin_only
from rejo.config import settings
from rejo.db import OutreachEvent, OutreachMessage, Prospect, Suppression, User, get_session
from rejo.outreach import EVENTS, send as sender

router = APIRouter(tags=["outreach"])
SCAN_WINDOW_S = 120   # link opens this soon after sending come from mail scanners
STATUSES = ("draft", "replied", "opted_out", "linkedin_sent", "linkedin_messaged", "no_linkedin", "sent", "viewed")


def _p(p: Prospect) -> dict:
    return {c: getattr(p, c) for c in ("id", "slug", "firm", "country", "city", "priority", "contact_name", "contact_title",
                                       "email", "language", "hook", "hook_facts", "channel", "rule", "status", "notes",
                                       "created_at", "updated_at")} | {"page_url": sender.page_url(p)}


async def _suppress(s: AsyncSession, value: str, reason: str) -> None:
    if not await s.get(Suppression, value.lower()):
        s.add(Suppression(value=value.lower(), reason=reason))


# ------------------------------------------------------------------ admin
@router.get("/admin/sales")
async def reach_list(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(text("""SELECT p.id, p.firm, p.country, p.priority, p.contact_name, p.contact_title, p.channel,
            p.hook, p.status, p.email IS NOT NULL AS has_email, p.updated_at,
            (SELECT e.kind FROM outreach_events e WHERE e.prospect_id = p.id ORDER BY e.at DESC LIMIT 1) last_event,
            (SELECT max(e.at) FROM outreach_events e WHERE e.prospect_id = p.id) last_event_at,
            (SELECT max(CASE e.kind WHEN 'progress_100' THEN 100 WHEN 'progress_75' THEN 75 WHEN 'progress_50' THEN 50
                                    WHEN 'progress_25' THEN 25 WHEN 'play' THEN 1 ELSE 0 END)
               FROM outreach_events e WHERE e.prospect_id = p.id) watched,
            (SELECT count(*) FROM outreach_events e WHERE e.prospect_id = p.id AND e.kind = 'page_view') views
        FROM prospects p ORDER BY p.priority, p.country, p.firm"""))).mappings().all()
    items = [dict(r) for r in rows]
    contacted = [r for r in items if r["status"] not in ("draft", "scheduled")]
    funnel = {"total": len(items), "contacted": len(contacted),
              "viewed": sum(1 for r in contacted if r["views"]), "watched_half": sum(1 for r in contacted if (r["watched"] or 0) >= 50),
              "replied": sum(1 for r in items if r["status"] == "replied"),
              "sent_today": await sender.sent_today(s), "daily_cap": settings().sales_daily_cap,
              "queued": await s.scalar(select(func.count()).select_from(OutreachMessage).where(OutreachMessage.status == "scheduled")),
              "ready": sum(1 for r in items if r["status"] == "draft" and r["channel"] == "email" and r["has_email"])}
    return {"items": items, "funnel": funnel}


class BulkIn(BaseModel):
    priority: str | None = None   # A | B | C; all priorities when empty


@router.post("/admin/sales/schedule-all")
async def schedule_all(body: BulkIn, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Queue the first email of every firm that may be emailed. Nothing goes out here: the queue sends them one at a
    time, spaced out, in each recipient's working hours, within the daily cap. Firms that can't be emailed are listed."""
    q = select(Prospect).where(Prospect.status == "draft")
    if body.priority:
        q = q.where(Prospect.priority == body.priority)
    scheduled, skipped = [], []
    for p in (await s.scalars(q.order_by(Prospect.priority, Prospect.firm))).all():
        m = await s.scalar(select(OutreachMessage).where(OutreachMessage.prospect_id == p.id, OutreachMessage.kind == "first"))
        if m is None or m.status != "draft":
            continue
        try:
            await sender.check(s, p, m)
        except sender.Blocked as exc:
            if p.channel == "email":   # LinkedIn-only firms are expected; list only the surprising ones
                skipped.append({"firm": p.firm, "reason": str(exc)})
            continue
        m.status, m.scheduled_at, m.error = "scheduled", sender.next_window(p.country), None
        p.status = "scheduled"
        scheduled.append(p.firm)
    await s.commit()
    return {"scheduled": len(scheduled), "firms": scheduled, "skipped": skipped,
            "daily_cap": settings().sales_daily_cap}


@router.post("/admin/sales/unschedule-all")
async def unschedule_all(_: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """Stop: everything still waiting in the queue goes back to draft."""
    n = 0
    for m in (await s.scalars(select(OutreachMessage).where(OutreachMessage.status == "scheduled"))).all():
        m.status, m.scheduled_at = "draft", None
        p = await s.get(Prospect, m.prospect_id)
        if m.kind == "first" and p.status == "scheduled":
            p.status = "draft"
        n += 1
    await s.commit()
    return {"unscheduled": n}


TITLES = {"dr.", "dr", "prof.", "prof", "prof.dr.", "dipl.-kfm.", "mag."}
PARTICLES = {"von", "van", "de", "der", "den", "di", "da", "du", "del", "della", "le", "la", "zu", "ten", "ter"}


def _name(p: Prospect) -> tuple[str, str, str]:
    """(academic title, full name without it, surname with its particles: 'von Wallwitz', "d'Arvieu")."""
    toks = (p.contact_name or "").replace(",", " ").split()
    title = " ".join(t for t in toks if t.lower() in TITLES)
    rest = [t for t in toks if t.lower() not in TITLES]
    if len(rest) < 2:
        return title, " ".join(rest), " ".join(rest)
    i = next((k for k in range(1, len(rest) - 1) if rest[k].lower() in PARTICLES), len(rest) - 1)
    return title, " ".join(rest), " ".join(rest[i:])


def salutation(p: Prospect) -> str:
    """Formal opening. Mr / Ms only when an admin set it; otherwise the full name (or the doctor title), never a guess."""
    title, full, last = _name(p)
    t = f"{title} " if title else ""
    if p.language == "de":
        if p.salutation in ("mr", "ms") and last:
            return f"{'Sehr geehrter Herr' if p.salutation == 'mr' else 'Sehr geehrte Frau'} {t}{last}"
        return f"Guten Tag {t}{full}".strip() if full else "Guten Tag"
    if p.language == "tr":   # Turkish: "Bey/Hanım" follow the first name; only when an admin set it
        first = full.split()[0] if full else ""
        if p.salutation in ("mr", "ms") and first:
            return f"Merhaba {first} {'Bey' if p.salutation == 'mr' else 'Hanım'}"
        return f"Merhaba {full}".strip() if full else "Merhaba"
    if p.salutation in ("mr", "ms") and last:
        return f"Dear {'Mr.' if p.salutation == 'mr' else 'Ms.'} {t}{last}"
    if title and last:
        return f"Dear {title} {last}"
    return f"Dear {full}" if full else "Dear Sir or Madam"


def connection_note(p: Prospect) -> str:
    """The LinkedIn connection-request note: formal, at most 300 characters (LinkedIn's limit), always with their page."""
    page, hi = sender.page_url(p), salutation(p) + ","
    if p.language == "de":
        variants = [
            f"{hi} ich habe rejo gegründet, Research für fundamentale Aktienteams. Für {p.firm} habe ich eine kurze Seite zu den "
            f"Lieferanten hinter Ihren Positionen vorbereitet: {page} Mit freundlichen Grüßen, Doğukan Gündoğan",
            f"{hi} ich habe rejo gegründet, Research für Aktienteams, und eine kurze Seite zu Ihren Positionen vorbereitet: "
            f"{page} Mit freundlichen Grüßen, Doğukan Gündoğan",
            f"{hi} eine kurze Seite zu Ihren Positionen: {page} Mit freundlichen Grüßen, Doğukan Gündoğan"]
    elif p.language == "tr":
        variants = [
            f"{hi} Münih'te rejo'yu kuruyorum: hisse araştırması yapan ekipler için şirketlerin tedarikçi ve müşteri ağını "
            f"kaynaklarıyla gösteren bir araç. {p.firm} için kısa bir sayfa hazırladım: {page} Görüşünüzü çok merak ederim. Doğukan",
            f"{hi} Münih'te rejo'yu kuruyorum, hisse araştırması için bir araç. Sizin için kısa bir sayfa hazırladım: {page} Doğukan",
            f"{hi} sizin için kısa bir sayfa: {page} Doğukan"]
    else:
        variants = [
            f"{hi} I founded rejo, research for fundamental equity teams. I have prepared a short page for {p.firm} on the "
            f"suppliers behind your holdings: {page} I would value your view. Kind regards, Doğukan Gündoğan",
            f"{hi} I founded rejo, research for fundamental equity teams, and have prepared a short page for {p.firm}: "
            f"{page} Kind regards, Doğukan Gündoğan",
            f"{hi} I founded rejo, research for equity teams, and have prepared a short page on your holdings: "
            f"{page} Kind regards, Doğukan Gündoğan",
            f"{hi} a short page on your holdings: {page} Kind regards, Doğukan Gündoğan"]
    return next((v for v in variants if len(v) <= 300), variants[-1])


def linkedin_message(p: Prospect, body: str) -> str:
    """The full LinkedIn message: the drafted text with a formal opening and sign-off, and their page."""
    parts = body.strip().split("\n\n")
    if parts and len(parts[0]) < 80 and parts[0].rstrip().endswith(","):   # "Hi Bo," -> "Dear Mr. Knudsen,"
        parts[0] = salutation(p) + ","
    text = "\n\n".join(parts)
    text = re.sub(r"^(Best|Cheers|Thanks),\s*$", "Kind regards,", text, flags=re.M)
    text = re.sub(r"^Beste Grüße,\s*$", "Mit freundlichen Grüßen,", text, flags=re.M)
    return f"{text}\n\n{sender.page_url(p)}"


def _search_url(p: Prospect) -> str:
    from urllib.parse import quote

    return f"https://www.linkedin.com/search/results/people/?keywords={quote(f'{p.contact_name or ""} {p.firm}'.strip())}"


@router.get("/admin/sales/linkedin-queue")
async def linkedin_queue(step: str = "connect", _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """The firms to reach on LinkedIn, one by one: `connect` (not contacted yet: send the note with a connection request,
    or the full message if already connected) or `followup` (note sent: once they accept, send the full message)."""
    want = ("draft",) if step == "connect" else ("linkedin_sent", "viewed")
    ps = (await s.scalars(select(Prospect).where(Prospect.channel == "linkedin", Prospect.status.in_(want))
                          .order_by(Prospect.priority, Prospect.country, Prospect.firm))).all()
    out = []
    for p in ps:
        if step == "followup" and p.status == "viewed" and not await s.scalar(select(OutreachEvent.id).where(
                OutreachEvent.prospect_id == p.id, OutreachEvent.kind == "marked_linkedin_sent")):
            continue
        m = await s.scalar(select(OutreachMessage).where(OutreachMessage.prospect_id == p.id, OutreachMessage.kind == "first"))
        full = linkedin_message(p, m.body_md if m else "")
        out.append({"id": p.id, "firm": p.firm, "country": p.country, "priority": p.priority, "contact_name": p.contact_name,
                    "contact_title": p.contact_title, "hook": p.hook, "facts": [f for f in (p.hook_facts or []) if f.get("url")][:2],
                    "page_url": sender.page_url(p), "search_url": _search_url(p), "note": connection_note(p), "message": full,
                    "status": p.status, "salutation": p.salutation, "language": p.language})
    return {"step": step, "items": out}


@router.get("/admin/sales/{pid}")
async def prospect(pid: int, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    p = await s.get(Prospect, pid)
    if p is None:
        raise HTTPException(404)
    msgs = (await s.scalars(select(OutreachMessage).where(OutreachMessage.prospect_id == pid).order_by(OutreachMessage.id))).all()
    evs = (await s.scalars(select(OutreachEvent).where(OutreachEvent.prospect_id == pid).order_by(OutreachEvent.at.desc()).limit(200))).all()
    first = msgs[0] if msgs else None
    linkedin = linkedin_message(p, first.body_md) if first else sender.page_url(p)
    return {"prospect": _p(p), "linkedin_text": linkedin, "linkedin_note": connection_note(p), "search_url": _search_url(p),
            "suppressed": await sender.suppressed(s, p.email),
            "messages": [{c: getattr(m, c) for c in ("id", "kind", "subject", "body_md", "status", "scheduled_at", "sent_at", "error")}
                         for m in msgs],
            "events": [{"kind": e.kind, "at": e.at, "meta": e.meta} for e in evs]}


@router.get("/admin/sales/messages/{mid}/preview", response_class=HTMLResponse)
async def preview(mid: int, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    m = await s.get(OutreachMessage, mid)
    p = await s.get(Prospect, m.prospect_id) if m else None
    if p is None:
        raise HTTPException(404)
    body, _t, _h = sender.render(p, m, preview=True)
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><body style='margin:16px;background:#fff'>{body}</body>")


class ProspectPatch(BaseModel):
    notes: str | None = Field(None, max_length=5000)
    status: str | None = None
    salutation: str | None = None   # mr | ms | "" (clear)


@router.patch("/admin/sales/{pid}")
async def prospect_update(pid: int, body: ProspectPatch, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    p = await s.get(Prospect, pid)
    if p is None:
        raise HTTPException(404)
    if body.notes is not None:
        p.notes = body.notes
    if body.salutation is not None:
        if body.salutation not in ("", "mr", "ms"):
            raise HTTPException(400, "salutation is mr, ms or empty")
        p.salutation = body.salutation or None
    if body.status is not None:
        if body.status not in STATUSES:
            raise HTTPException(400, "unknown status")
        if body.status == "opted_out" and p.email:
            await _suppress(s, p.email, "opted out (marked by hand)")
        p.status = body.status
        s.add(OutreachEvent(prospect_id=p.id, kind=f"marked_{body.status}"))
    p.updated_at = datetime.now(timezone.utc)
    await s.commit()
    return {"ok": True}


class MessageIn(BaseModel):
    subject: str = Field(max_length=300)
    body_md: str = Field(max_length=20000)


@router.put("/admin/sales/messages/{mid}")
async def message_update(mid: int, body: MessageIn, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    m = await s.get(OutreachMessage, mid)
    if m is None:
        raise HTTPException(404)
    if m.status == "sent":
        raise HTTPException(409, "already sent")
    m.subject, m.body_md = body.subject, body.body_md
    await s.commit()
    return {"ok": True}


@router.post("/admin/sales/messages/{mid}/{action}")
async def message_action(mid: int, action: str, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    m = await s.get(OutreachMessage, mid)
    p = await s.get(Prospect, m.prospect_id) if m else None
    if p is None or action not in ("test", "send", "schedule", "unschedule"):
        raise HTTPException(404)
    try:
        if action == "test":
            return await sender.send_test(mid)
        if action == "send":
            return await sender.send(mid)
        if action == "schedule":
            await sender.check(s, p, m)
            m.status, m.scheduled_at, m.error = "scheduled", sender.next_window(p.country), None
            p.status = "scheduled" if m.kind == "first" else p.status
        else:
            if m.status != "scheduled":
                raise HTTPException(409, "not scheduled")
            m.status, m.scheduled_at = "draft", None
            p.status = "draft" if m.kind == "first" else p.status
        await s.commit()
        return {"ok": True, "scheduled_at": m.scheduled_at}
    except sender.Blocked as exc:
        raise HTTPException(409, str(exc))


@router.post("/admin/sales/{pid}/follow-up")
async def follow_up(pid: int, _: User = Depends(admin_only), s: AsyncSession = Depends(get_session)):
    """A second (at most third) email to a firm that was emailed and has not replied or opted out."""
    p = await s.get(Prospect, pid)
    if p is None:
        raise HTTPException(404)
    msgs = (await s.scalars(select(OutreachMessage).where(OutreachMessage.prospect_id == pid).order_by(OutreachMessage.id))).all()
    if p.status not in ("sent", "viewed") or not any(m.status == "sent" for m in msgs):
        raise HTTPException(409, "only after a sent email, and never after a reply or opt-out")
    if sum(1 for m in msgs if m.kind == "follow_up") >= 2 or any(m.kind == "follow_up" and m.status != "sent" for m in msgs):
        raise HTTPException(409, "at most two follow-ups, one at a time")
    first = msgs[0]
    name = sender.first_name(p)
    de = p.language == "de"
    body = ((f"Hallo {name},\n\n" if name else "Guten Tag,\n\n") + "kurz nachgefasst zu meiner Nachricht unten. "
            "Falls es gerade nicht passt, antworten Sie einfach mit „nein“, dann schreibe ich nicht mehr.\n\nBeste Grüße,\nDoğukan Gündoğan"
            if de else (f"Hi {name},\n\n" if name else "Hello,\n\n") + "A short follow-up on my note below. If it's not a fit, "
            "just reply \"no\" and I won't write again.\n\nBest,\nDoğukan Gündoğan")
    m = OutreachMessage(prospect_id=pid, kind="follow_up", subject=f"Re: {first.subject}", body_md=body)
    s.add(m)
    await s.commit()
    return {"id": m.id}


# ------------------------------------------------------------------ public: personal page, its events, the opt-out
@router.get("/outreach/p/{tok}")
async def page(tok: str, req: Request, s: AsyncSession = Depends(get_session)):
    _limit(f"opage:{_ip(req)}", 120, 3600)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None or p.status == "opted_out":
        raise HTTPException(404)
    facts = [f for f in (p.hook_facts or []) if f.get("url")][:4]
    return {"firm": p.firm, "first_name": sender.first_name(p), "language": p.language, "hook": p.hook, "facts": facts,
            "video": {"src": "/demo/rejo-tour.mp4", "poster": "/demo/rejo-tour-poster.jpg", "captions": "/demo/rejo-tour.en.vtt"},
            "contact": settings().sales_from.split("<")[-1].rstrip(">"), "youtube": settings().demo_youtube_url,
            "booking": settings().booking_url}


@router.get("/outreach/p/{tok}/map")
async def page_map(tok: str, req: Request, s: AsyncSession = Depends(get_session)):
    """The firm's holdings and their sourced suppliers: suppliers several holdings share first (a hidden concentration),
    then each holding's most important ones. A small, read-only teaser: names, the link and one public source."""
    from rejo.supplychain.run import _bad_name

    _limit(f"omap:{_ip(req)}", 60, 3600)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None or p.status == "opted_out":
        raise HTTPException(404)
    hs = [h for h in (p.holdings or []) if h.get("ticker")]
    if not hs:
        return {"holdings": [], "suppliers": [], "links": [], "basis": p.holdings_basis}
    tick = {h["ticker"].upper(): h for h in hs} | {h["ticker"].upper().split(".")[0]: h for h in hs}
    ents = (await s.execute(text("""SELECT DISTINCT ON (upper(ticker)) id, name, upper(ticker) t FROM entities
        WHERE upper(ticker) = ANY(:t) ORDER BY upper(ticker), in_universe DESC, id"""), {"t": list(tick)})).mappings().all()
    held = {e["id"]: {"id": e["id"], "name": e["name"], "ticker": e["t"], "weight": tick[e["t"]].get("weight")} for e in ents}
    if not held:
        return {"holdings": [], "suppliers": [], "links": [], "basis": p.holdings_basis}
    rows = (await s.execute(text("""SELECT r.buyer_id, r.supplier_id, s.name supplier, r.what, r.importance,
            r.evidence->0->>'url' url,
            (SELECT count(DISTINCT x.buyer_id) FROM supply_relations x WHERE x.supplier_id = r.supplier_id AND x.status = 'verified') reach
        FROM supply_relations r JOIN entities s ON s.id = r.supplier_id
        WHERE r.buyer_id = ANY(:ids) AND r.status = 'verified' AND r.supplier_id <> ALL(:ids)
          AND r.relation IN ('supplier', 'co_manufacturer')"""), {"ids": list(held)})).mappings().all()
    rows = [r for r in rows if not _bad_name(r["supplier"])]
    by_sup: dict[int, list] = {}
    for r in rows:
        by_sup.setdefault(r["supplier_id"], []).append(r)
    rank = {"sole": 3, "major": 2, "minor": 1}

    def score(sid: int) -> tuple:
        rs = by_sup[sid]
        buyers = {r["buyer_id"] for r in rs}
        return (-len(buyers), -len(buyers) / max(1, rs[0]["reach"]), -max(rank.get(r["importance"], 0) for r in rs), rs[0]["supplier"])

    shared = [sid for sid in sorted(by_sup, key=score) if len({r["buyer_id"] for r in by_sup[sid]}) >= 2][:8]
    pick = list(shared)
    for b in sorted(held, key=lambda i: -(held[i]["weight"] or 0)):   # then the top supplier of each holding, by weight
        if len(pick) >= 16:
            break
        own = sorted((r for r in rows if r["buyer_id"] == b and r["supplier_id"] not in pick),
                     key=lambda r: (-rank.get(r["importance"], 0), -(r["url"] is not None)))
        pick += [r["supplier_id"] for r in own[:2]]
    pick = pick[:16]
    links = [{"supplier": r["supplier_id"], "holding": r["buyer_id"], "what": (r["what"] or "")[:80], "url": r["url"]}
             for r in rows if r["supplier_id"] in pick]
    used = {lk["holding"] for lk in links}
    suppliers = [{"id": sid, "name": by_sup[sid][0]["supplier"], "shared": len({r["buyer_id"] for r in by_sup[sid]}) >= 2} for sid in pick]
    holdings = sorted((h for i, h in held.items() if i in used), key=lambda h: -(h["weight"] or 0))[:12]
    keep = {h["id"] for h in holdings}
    return {"holdings": holdings, "suppliers": suppliers, "links": [lk for lk in links if lk["holding"] in keep],
            "basis": p.holdings_basis, "mapped": len(held), "disclosed": len(hs)}


@router.get("/outreach/p/{tok}/pdf")
async def page_pdf(tok: str, req: Request, preview: bool = False, s: AsyncSession = Depends(get_session)):
    """The one-pager, counted on the firm's timeline (the email links here, not to the file)."""
    from fastapi.responses import RedirectResponse

    _limit(f"opdf:{_ip(req)}", 60, 3600)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is not None and p.status != "opted_out" and not preview:
        # Mail security filters open every link seconds after delivery; a click that fast is a scan, not a reader.
        last = await s.scalar(select(func.max(OutreachMessage.sent_at)).where(OutreachMessage.prospect_id == p.id))
        scan = last is not None and (datetime.now(timezone.utc) - last).total_seconds() < SCAN_WINDOW_S
        s.add(OutreachEvent(prospect_id=p.id, kind="link_scan" if scan else "pdf_download", meta={"from": "email", "link": "pdf"}))
        await s.commit()
    return RedirectResponse(f"{settings().app_url}/demo/rejo-one-pager.pdf", status_code=302)


class NoteIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    email: str | None = Field(None, max_length=200)


@router.post("/outreach/p/{tok}/note")
async def page_note(tok: str, body: NoteIn, req: Request, s: AsyncSession = Depends(get_session)):
    """"Anything else?" on the personal page: stored on the firm's timeline and forwarded to the sales inbox."""
    from rejo.auth import email as mail
    from rejo.auth.routes import EMAIL_RE

    _limit(f"onote:{_ip(req)}", 5, 3600)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None or p.status == "opted_out":
        raise HTTPException(404)
    reply = (body.email or "").strip().lower() or None
    if reply and not EMAIL_RE.match(reply):
        raise HTTPException(400, "please enter a valid email")
    s.add(OutreachEvent(prospect_id=p.id, kind="message", meta={"text": body.text.strip(), "email": reply}))
    if p.status in ("draft", "scheduled", "sent", "viewed", "linkedin_sent"):
        p.status = "replied"
    await s.commit()
    who = f"{p.contact_name or 'Someone'} at {p.firm}"
    page = f"{settings().app_url}/admin/sales/{p.id}"
    text_ = f"{who} wrote on their rejo page:\n\n{body.text.strip()}\n\nReply to: {reply or 'not given'}\n{page}"
    await mail.deliver(settings().sales_reply_to, f"rejo: message from {p.firm}",
                       f"<p>{html.escape(who)} wrote on their rejo page:</p><blockquote>{html.escape(body.text.strip())}</blockquote>"
                       f"<p>Reply to: {html.escape(reply or 'not given')}</p><p><a href=\"{page}\">Open in admin</a></p>",
                       text_, reply_to=reply)
    return {"ok": True}


class EventIn(BaseModel):
    kind: str
    meta: dict = {}


@router.post("/outreach/p/{tok}/event")
async def page_event(tok: str, body: EventIn, req: Request, s: AsyncSession = Depends(get_session)):
    _limit(f"oevent:{_ip(req)}", 300, 3600)
    if body.kind not in EVENTS:
        raise HTTPException(400)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None:
        raise HTTPException(404)
    meta = {k: str(v)[:100] for k, v in list(body.meta.items())[:5]}
    kind = body.kind
    if kind == "page_view":   # a "view" seconds after sending is a mail filter rendering the page, not a reader
        last = await s.scalar(select(func.max(OutreachMessage.sent_at)).where(OutreachMessage.prospect_id == p.id))
        if last is not None and (datetime.now(timezone.utc) - last).total_seconds() < SCAN_WINDOW_S:
            kind, meta = "link_scan", {**meta, "link": "page"}
    s.add(OutreachEvent(prospect_id=p.id, kind=kind, meta=meta))
    if kind == "page_view" and p.status == "sent":
        p.status = "viewed"
    await s.commit()
    return {"ok": True}


async def _unsubscribe(tok: str, s: AsyncSession) -> Prospect | None:
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None:
        return None
    if p.email:
        await _suppress(s, p.email, "unsubscribed")
    if p.status != "opted_out":
        p.status = "opted_out"
        s.add(OutreachEvent(prospect_id=p.id, kind="unsubscribed"))
    await s.commit()
    return p


@router.get("/outreach/u/{tok}", response_class=HTMLResponse)
async def unsubscribe_page(tok: str, req: Request, s: AsyncSession = Depends(get_session)):
    """A confirm button (link scanners open GET links, so only the POST unsubscribes)."""
    _limit(f"ounsub:{_ip(req)}", 60, 3600)
    p = await s.scalar(select(Prospect).where(Prospect.page_token == tok))
    if p is None:
        raise HTTPException(404)
    done = p.status == "opted_out"
    msg = "You are unsubscribed. We won't email you again." if done else "Stop emails from rejo to this address?"
    form = "" if done else (f'<form method="post" action="{html.escape(settings().app_url)}/api/outreach/u/{html.escape(tok)}">'
                            '<button style="background:#d4401c;color:#fff;border:0;padding:10px 18px;font-size:15px">Unsubscribe</button></form>')
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=robots content=noindex><title>rejo</title>"
                        f"<body style='font-family:Inter,Arial,sans-serif;max-width:480px;margin:60px auto;padding:0 16px'>"
                        f"<h1 style='font-family:Georgia,serif;font-weight:400'>rejo</h1><p>{msg}</p>{form}</body>")


@router.post("/outreach/u/{tok}", response_class=HTMLResponse)
async def unsubscribe(tok: str, req: Request, s: AsyncSession = Depends(get_session)):
    """One-click (RFC 8058) and the confirm button both land here."""
    _limit(f"ounsub:{_ip(req)}", 60, 3600)
    if await _unsubscribe(tok, s) is None:
        raise HTTPException(404)
    return HTMLResponse("<!doctype html><meta charset=utf-8><body style='font-family:Inter,Arial,sans-serif;max-width:480px;"
                        "margin:60px auto;padding:0 16px'><p>You are unsubscribed. We won't email you again.</p></body>")


# ------------------------------------------------------------------ Resend webhook
def verify_svix(secret: str, headers, body: bytes) -> bool:
    """Svix signature: base64(HMAC-SHA256(secret, f"{id}.{timestamp}.{body}")), compared against every v1 signature."""
    sid, ts, sigs = headers.get("svix-id"), headers.get("svix-timestamp"), headers.get("svix-signature") or ""
    if not (sid and ts and sigs) or abs(time.time() - int(ts)) > 300:
        return False
    key = base64.b64decode(secret.split("_", 1)[1] if secret.startswith("whsec_") else secret)
    want = base64.b64encode(hmac.new(key, f"{sid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(want, part.split(",", 1)[1]) for part in sigs.split() if part.startswith("v1,"))


@router.post("/hooks/resend")
async def resend_hook(req: Request, s: AsyncSession = Depends(get_session)):
    secret = settings().resend_webhook_secret
    body = await req.body()
    if not secret or not verify_svix(secret, req.headers, body):
        raise HTTPException(401)
    ev = await req.json()
    kind = (ev.get("type") or "").removeprefix("email.")
    mid = (ev.get("data") or {}).get("email_id")
    m = await s.scalar(select(OutreachMessage).where(OutreachMessage.resend_id == mid)) if mid else None
    if m is None or kind not in ("delivered", "bounced", "complained", "delivery_delayed"):
        return {"ok": True}
    p = await s.get(Prospect, m.prospect_id)
    s.add(OutreachEvent(prospect_id=p.id, kind=kind, meta={"message_id": m.id}))
    if kind in ("bounced", "complained") and p.email:
        await _suppress(s, p.email, kind)
        p.status = "bounced" if kind == "bounced" else "opted_out"
    await s.commit()
    return {"ok": True}

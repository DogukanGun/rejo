"""Rendering and sending one outreach email, the guards in front of it, and the scheduled queue."""

from __future__ import annotations

import html
import logging
import random
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select

from rejo.auth import email
from rejo.config import settings
from rejo.db import OutreachEvent, OutreachMessage, Prospect, Suppression, session
from rejo.outreach import CONSENT

log = logging.getLogger("rejo.outreach")
TZ = {"UK": "Europe/London", "Ireland": "Europe/Dublin", "Portugal": "Europe/Lisbon"}   # everything else: CET
WINDOW = (time(8, 0), time(17, 0))
SIGNOFF = re.compile(r"^(best|kind regards|regards|cheers|thanks|many thanks|beste grüße|viele grüße|mit freundlichen grüßen|"
                     r"freundliche grüße|bien à vous|cordialement)\b", re.I)
GAP = (120, 240)          # seconds between two sends from the queue


class Blocked(Exception):
    """A send the rules do not allow; the message says why."""


def page_url(p: Prospect) -> str:
    return f"{settings().app_url}/v/{p.page_token}"


def unsub_url(p: Prospect) -> str:
    return f"{settings().app_url}/api/outreach/u/{p.page_token}"


def first_name(p: Prospect) -> str | None:
    return (p.contact_name or "").split()[0] if p.contact_name else None


def render(p: Prospect, m: OutreachMessage, preview: bool = False) -> tuple[str, str, dict]:
    """(html, text, headers): the drafted body, a video thumbnail linking to the firm's personal page, and a footer with
    who is writing and a one-click opt-out (also as List-Unsubscribe headers)."""
    s = settings()
    page, unsub = page_url(p), unsub_url(p)
    if preview:   # test sends and previews: clicking them must not count as the firm's own visit
        page += "?preview=1"
    watch = (f"Ich habe für {p.firm} eine kurze Seite vorbereitet: ein einminütiger Rundgang und die Lieferanten hinter Ihren Positionen."
             if p.language == "de" else
             f"I put together a short page for {p.firm}: a one-minute tour and the suppliers behind your holdings.")
    cta = "Rundgang ansehen (1 Min.)" if p.language == "de" else "Watch the 1-minute tour"
    pdf_label = "Überblick auf einer Seite (PDF)" if p.language == "de" else "One-page overview (PDF)"
    pdf = f"{s.app_url}/api/outreach/p/{p.page_token}/pdf" + ("?preview=1" if preview else "")
    optout = "Kein Interesse? Abmelden" if p.language == "de" else "Not interested? Unsubscribe"
    parts = [par for par in m.body_md.strip().split("\n\n") if par.strip()]
    # The video goes right before the sign-off ("Best," / "Beste Grüße,"), or at the end when there is none.
    cut = next((i for i in range(len(parts) - 1, 0, -1) if SIGNOFF.match(parts[i])), len(parts))
    para = lambda par: f'<p style="margin:0 0 14px">{html.escape(par).replace(chr(10), "<br>")}</p>'  # noqa: E731
    video = (f'<p style="margin:0 0 10px">{html.escape(watch)}</p>'
             f'<a href="{page}" style="text-decoration:none"><img src="{s.app_url}/demo/email-thumb.jpg" width="320" height="180" '
             f'alt="&#9654; {html.escape(cta)}" style="display:block;width:320px;max-width:100%;height:auto;border:0;border-radius:6px"></a>'
             f'<p style="margin:8px 0 16px"><a href="{page}" style="color:#d4401c;font-weight:600;text-decoration:none">'
             f'&#9654;&#xFE0E; {html.escape(cta)}</a><span style="color:#c9bfae"> &nbsp;&middot;&nbsp; </span>'
             f'<a href="{pdf}" style="color:#7a7266;text-decoration:none">{html.escape(pdf_label)}</a></p>')
    foot = (f'<p style="margin-top:22px;font-size:12px;color:#7a7266">rejo · Munich, Germany · '
            f'<a href="{s.site_url}/impressum" style="color:#7a7266">Impressum</a> · '
            f'<a href="{unsub}" style="color:#7a7266">{optout}</a></p>')
    tail = "".join(map(para, parts[cut:]))
    if cut < len(parts):   # "Best,\nName\nrejo · ..." -> "Best," and the branded signature in place of the typed one
        tail = para(parts[cut].split("\n")[0]) + signature() + "".join(map(para, parts[cut + 1:]))
    body = (f'<div style="font-family:Inter,Arial,sans-serif;font-size:15px;line-height:1.55;color:#161412;max-width:560px">'
            f'{"".join(map(para, parts[:cut]))}{video}{tail}{foot}</div>')
    text = ("\n\n".join(parts[:cut] + [f"{watch}\n{cta}: {page}\n{pdf_label}: {pdf}"] + parts[cut:])
            + f"\n\n--\nrejo · Munich, Germany · {s.site_url}/impressum\n{optout}: {unsub}\n")
    headers = {"List-Unsubscribe": f"<{unsub}>, <mailto:{s.sales_reply_to}?subject=unsubscribe>",
               "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return body, text, headers


def signature() -> str:
    """Name, role and links next to the red rejo mark, in the brand colours (a table: renders the same in Gmail and Outlook)."""
    s = settings()
    name = html.escape(s.sales_from.split("<")[0].strip())
    addr = s.sales_from.split("<")[-1].rstrip(">")
    site = s.site_url.removeprefix("https://")
    return ('<table cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;margin:2px 0 18px"><tr>'
            '<td style="vertical-align:top;padding:2px 12px 0 0"><div style="width:38px;height:38px;background:#d4401c;color:#ffffff;'
            'font-family:Georgia,serif;font-size:24px;line-height:36px;text-align:center;border-radius:3px">r</div></td>'
            '<td style="vertical-align:top;border-left:2px solid #d4401c;padding:0 0 0 12px;font-family:Inter,Arial,sans-serif;'
            'font-size:14px;line-height:1.5">'
            f'<div style="font-weight:700;color:#161412">{name}</div>'
            '<div style="color:#7a7266">Founder &middot; <span style="font-family:Georgia,serif;font-size:15px;color:#161412">rejo</span>, Munich</div>'
            f'<div><a href="{s.site_url}" style="color:#d4401c;text-decoration:none;font-weight:600">{site}</a>'
            f'<span style="color:#c9bfae"> &nbsp;|&nbsp; </span><a href="mailto:{addr}" style="color:#d4401c;text-decoration:none">{addr}</a></div>'
            '</td></tr></table>')


async def suppressed(s, addr: str | None) -> bool:
    if not addr:
        return False
    a = addr.lower()
    return await s.scalar(select(Suppression.value).where(or_(Suppression.value == a, Suppression.value == "@" + a.split("@")[-1]))) is not None


async def sent_today(s) -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return await s.scalar(select(func.count()).select_from(OutreachEvent).where(OutreachEvent.kind == "sent",
                                                                             OutreachEvent.at >= start)) or 0


async def check(s, p: Prospect, m: OutreachMessage) -> None:
    if p.channel != "email" or p.country in CONSENT:
        raise Blocked("this firm is LinkedIn / intro only (consent rule): copy the message instead")
    if not p.email:
        raise Blocked("no firm-published email address")
    if p.status in ("opted_out", "bounced"):
        raise Blocked(f"this firm is {p.status.replace('_', ' ')}")
    if p.status == "replied":
        raise Blocked("they already replied; answer from your inbox")
    if await suppressed(s, p.email):
        raise Blocked("this address is on the suppression list")
    if m.status == "sent":
        raise Blocked("this message was already sent")
    if m.kind == "first" and p.status not in ("draft", "scheduled"):
        raise Blocked("the first email to this firm was already sent")
    if not m.subject.strip() or not m.body_md.strip():
        raise Blocked("subject and body are required")
    if await sent_today(s) >= settings().sales_daily_cap:
        raise Blocked(f"daily cap of {settings().sales_daily_cap} emails reached")


async def send(message_id: int) -> dict:
    """Send one message now, after the guards. Raises Blocked."""
    s_ = settings()
    async with session() as s:
        m = await s.get(OutreachMessage, message_id)
        p = await s.get(Prospect, m.prospect_id) if m else None
        if m is None or p is None:
            raise Blocked("no such message")
        await check(s, p, m)
        body, text, headers = render(p, m)
        ok, ref = await email.deliver(p.email, m.subject, body, text, from_=s_.sales_from, reply_to=s_.sales_reply_to, headers=headers)
        now = datetime.now(timezone.utc)
        if not ok:
            m.status, m.error = "failed", ref
            await s.commit()
            raise Blocked(f"not sent: {ref}")
        m.status, m.sent_at, m.resend_id, m.error = "sent", now, ref, None
        p.status, p.updated_at = "sent", now
        s.add(OutreachEvent(prospect_id=p.id, kind="sent", meta={"message_id": m.id, "kind": m.kind}))
        await s.commit()
    return {"ok": True, "id": ref}


async def send_test(message_id: int) -> dict:
    """The same email to our own reply-to address, so it can be checked in a real inbox. Changes nothing."""
    s_ = settings()
    async with session() as s:
        m = await s.get(OutreachMessage, message_id)
        p = await s.get(Prospect, m.prospect_id) if m else None
        if m is None or p is None:
            raise Blocked("no such message")
        body, text, headers = render(p, m, preview=True)
    ok, ref = await email.deliver(s_.sales_reply_to, f"[TEST] {m.subject}", body, text, from_=s_.sales_from,
                                  reply_to=s_.sales_reply_to, headers=headers)
    if not ok:
        raise Blocked(f"not sent: {ref}")
    return {"ok": True, "to": s_.sales_reply_to}


def next_window(country: str | None, after: datetime | None = None) -> datetime:
    """The next working-hours moment (Mon-Fri 08:00-17:00) in the recipient's time zone, as UTC."""
    tz = ZoneInfo(TZ.get(country or "", "Europe/Berlin"))
    t = (after or datetime.now(timezone.utc)).astimezone(tz)
    for _ in range(14):
        if t.weekday() < 5 and WINDOW[0] <= t.time() < WINDOW[1]:
            return t.astimezone(timezone.utc)
        if t.weekday() < 5 and t.time() < WINDOW[0]:
            t = t.replace(hour=8, minute=random.randint(5, 50), second=0, microsecond=0)
        else:
            t = (t + timedelta(days=1)).replace(hour=8, minute=random.randint(5, 50), second=0, microsecond=0)
    return t.astimezone(timezone.utc)


async def tick() -> dict:
    """Send the next due scheduled message, at most one per call and never two within GAP of each other."""
    out = {"sent": 0}
    async with session() as s:
        last = await s.scalar(select(func.max(OutreachMessage.sent_at)))
        if last and (datetime.now(timezone.utc) - last).total_seconds() < random.randint(*GAP):
            return out
        m = await s.scalar(select(OutreachMessage).where(OutreachMessage.status == "scheduled",
                                                         OutreachMessage.scheduled_at <= datetime.now(timezone.utc))
                           .order_by(OutreachMessage.scheduled_at).limit(1))
        if m is None:
            return out
        p = await s.get(Prospect, m.prospect_id)
        if next_window(p.country) > datetime.now(timezone.utc) + timedelta(minutes=1):   # outside their working hours
            m.scheduled_at = next_window(p.country)
            await s.commit()
            return out
        mid = m.id
    try:
        await send(mid)
        out["sent"] = 1
    except Blocked as exc:
        async with session() as s:
            m = await s.get(OutreachMessage, mid)
            if m.status == "scheduled":
                cap = "daily cap" in str(exc)
                m.status = "scheduled" if cap else "failed"
                m.error = str(exc)
                if cap:
                    m.scheduled_at = next_window(None, datetime.now(timezone.utc) + timedelta(hours=12))
            await s.commit()
        out["blocked"] = str(exc)
    return out


async def purge(days: int = 365) -> int:
    """Privacy notice promise: outreach data goes 12 months after the last contact. The firm row stays (so it is never
    written to twice by accident) but loses the person, its messages and its events; suppressions are kept for good."""
    from sqlalchemy import delete, exists

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with session() as s:
        stale = (await s.scalars(select(Prospect.id).where(
            Prospect.status.notin_(("draft", "scheduled")), Prospect.updated_at < cutoff, Prospect.contact_name.isnot(None),
            ~exists().where(OutreachEvent.prospect_id == Prospect.id, OutreachEvent.at >= cutoff)))).all()
        if stale:
            await s.execute(delete(OutreachEvent).where(OutreachEvent.prospect_id.in_(stale)))
            await s.execute(delete(OutreachMessage).where(OutreachMessage.prospect_id.in_(stale)))
            for p in (await s.scalars(select(Prospect).where(Prospect.id.in_(stale)))).all():
                p.contact_name = p.contact_title = None
                p.notes, p.hook_facts = "", []
            await s.commit()
    return len(stale)

"""Transactional email through Resend (https://resend.com). Without a key (local dev) the mail is logged instead."""

from __future__ import annotations

import logging

import httpx

from rejo.config import settings

log = logging.getLogger("rejo.auth")


async def deliver(to: str, subject: str, html: str, text: str, *, from_: str | None = None, reply_to: str | None = None,
                  headers: dict | None = None) -> tuple[bool, str | None]:
    """Send one email; (sent, Resend message id or error text)."""
    s = settings()
    if not s.resend_api_key:
        log.warning("email (not sent, no RESEND_API_KEY) to=%s subject=%s\n%s", to, subject, text)
        return False, "no RESEND_API_KEY"
    payload = {"from": from_ or s.mail_from, "to": [to], "subject": subject, "html": html, "text": text}
    if reply_to:
        payload["reply_to"] = reply_to
    if headers:
        payload["headers"] = headers
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {s.resend_api_key}"}, json=payload)
    if r.status_code >= 300:
        log.error("email to=%s subject=%r failed: resend %s %s", to, subject, r.status_code, r.text[:300])
        return False, f"resend {r.status_code}: {r.text[:200]}"
    mid = r.json().get("id")
    log.info("email sent to=%s subject=%r id=%s", to, subject, mid)
    return True, mid


async def send(to: str, subject: str, html: str, text: str) -> bool:
    return (await deliver(to, subject, html, text))[0]


def _wrap(title: str, body: str, cta: str | None = None, url: str | None = None) -> str:
    button = (f'<p style="margin:28px 0"><a href="{url}" style="background:#d4401c;color:#fff;padding:12px 20px;'
              f'text-decoration:none;font-weight:600;border-radius:2px">{cta}</a></p>') if cta else ""
    return (f'<div style="font-family:Georgia,serif;background:#f6f1e7;padding:32px"><div style="max-width:520px;margin:auto;'
            f'background:#fbf8f2;border-top:3px solid #161412;padding:28px;font-family:Inter,Arial,sans-serif;color:#161412">'
            f'<div style="font-family:Georgia,serif;font-size:26px">rejo</div><h1 style="font-family:Georgia,serif;font-weight:400;'
            f'font-size:24px">{title}</h1><div style="font-size:15px;line-height:1.6;color:#4a443c">{body}</div>{button}'
            f'<p style="font-size:12px;color:#7a7266">If you did not ask for this, ignore this email.</p></div></div>')


async def login_link(to: str, url: str, first: bool) -> bool:
    title = "Your access to rejo is ready" if first else "Sign in to rejo"
    body = ("Your request was approved. Use the button below to sign in; the link works once and expires in 15 minutes."
            if first else "Use the button below to sign in. The link works once and expires in 15 minutes.")
    return await send(to, title, _wrap(title, body, "Sign in to rejo", url), f"{title}\n\n{body}\n\n{url}")


async def invited(to: str, org_name: str, inviter: str | None, url: str) -> bool:
    import html

    title = f"You're invited to {org_name} on rejo"
    who = f"{inviter} invited you" if inviter else "You were invited"
    body = (f"{html.escape(who)} to join <b>{html.escape(org_name)}</b> on rejo, the research workspace your team shares. "
            "Use the button below to sign in; the link works once and expires in 7 days.")
    return await send(to, title, _wrap(html.escape(title), body, "Join on rejo", url),
                      f"{title}\n\n{who} to join {org_name} on rejo. The link works once and expires in 7 days.\n\n{url}")


async def request_received(to: str) -> bool:
    title = "We received your request"
    body = "Thanks for your interest in rejo. We review every request by hand and will email you when your access is ready."
    return await send(to, title, _wrap(title, body), f"{title}\n\n{body}")


async def notify_admin(req: dict) -> bool:
    s = settings()
    if not s.admin_notify_email:
        return False
    lines = "<br>".join(f"<b>{k}</b>: {v}" for k, v in req.items() if v)
    return await send(s.admin_notify_email, f"rejo access request: {req.get('email')}",
                      _wrap("New access request", lines, "Review in admin", f"{s.app_url}/admin"),
                      "\n".join(f"{k}: {v}" for k, v in req.items() if v))


async def mentioned(to: str, who: str, thesis: str, quote: str | None, body: str, url: str) -> bool:
    import html

    title = f"{who} mentioned you on “{thesis}”"
    q = f'<p style="border-left:3px solid #d4401c;padding-left:10px;color:#7a7266">{html.escape(quote[:300])}</p>' if quote else ""
    return await send(to, title, _wrap(html.escape(title), f"{q}<p>{html.escape(body[:1500])}</p>", "Open the document", url),
                      f"{title}\n\n{quote or ''}\n\n{body}\n\n{url}")

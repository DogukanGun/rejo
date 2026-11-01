"""Sales outreach: the reach list (firms, their published inbox, a hook from our supply research), one personal page per
firm with the demo video, and email sent by hand from the admin panel through Resend.

Rules kept in code:
- only firm-published addresses (never guessed); firms in consent countries are never emailed, only LinkedIn / intros;
- nothing is sent without an admin's click; a daily cap and spacing; every email carries a one-click opt-out and every
  opt-out, bounce or complaint is suppressed for good;
- no tracking pixel; interest is measured only on the personal page, without cookies."""

from __future__ import annotations

import re
import secrets

# B2B email to a person needs prior consent here (see marketing/prospects/README.md): LinkedIn / intro only.
CONSENT = {"Germany", "Austria", "Denmark", "Spain", "Italy", "Poland", "Switzerland"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EVENTS = {"page_view", "play", "progress_25", "progress_50", "progress_75", "progress_100", "cta_click", "pdf_download", "map_click"}


def token() -> str:
    return secrets.token_urlsafe(18)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:80]

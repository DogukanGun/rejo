"""Collab tokens: `<base64url payload>.<base64url HMAC-SHA256>`, valid for 10 minutes. The collab server holds the
same secret and refuses anything unsigned, expired, or for a document other than the one named in the token."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from rejo.config import settings

TTL_S = 600


def secret() -> bytes:
    s = settings()
    if s.collab_secret:
        return s.collab_secret.encode()
    return hmac.new(s.secret_key.encode(), b"rejo-collab", hashlib.sha256).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue(*, user_id: int, name: str, org_id: int | None, doc: str, readonly: bool, now: float | None = None) -> str:
    payload = {"u": user_id, "n": name, "o": org_id, "d": doc, "ro": readonly, "exp": int((now or time.time()) + TTL_S)}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(secret(), body.encode(), hashlib.sha256).digest())}"


def verify(token: str, doc: str, now: float | None = None) -> dict | None:
    """The same check the collab server makes (kept here for tests and for the API's own use)."""
    try:
        body, sig = token.split(".", 1)
        if not hmac.compare_digest(_unb64(sig), hmac.new(secret(), body.encode(), hashlib.sha256).digest()):
            return None
        p = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if p.get("d") != doc or p.get("exp", 0) < (now or time.time()):
        return None
    return p

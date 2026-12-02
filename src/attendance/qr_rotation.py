"""Rotating check-in QR tokens.

A session keeps one random secret (`qr_codes.code`) that never leaves the server.
The QR shows a token that changes every STEP_SECONDS:

    <session id, base64url>.<window number>.<HMAC-SHA256(secret, "id:window"), base64url>

A token is accepted for its own window and GRACE_STEPS windows after it, so a
photo of the screen sent to someone who is not there stops working within about
a minute and a half, while a person who scans and then has to log in still makes it.
Tokens are computed, never stored. Both sides use the server clock.
"""

import base64
import binascii
import hashlib
import hmac
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

STEP_SECONDS = 30
GRACE_STEPS = 2
MAC_BYTES = 16
TOKEN_PATTERN = r"^[A-Za-z0-9_-]{22}\.[0-9]{1,12}\.[A-Za-z0-9_-]{22}$"

Verdict = Literal["ok", "expired", "invalid"]


@dataclass(frozen=True)
class QrToken:
    session_id: uuid.UUID
    window: int
    mac: str


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def window_of(now: datetime) -> int:
    return int(now.timestamp()) // STEP_SECONDS


def rotates_at(window: int) -> datetime:
    """When the token of this window stops being the one on screen."""
    return datetime.fromtimestamp((window + 1) * STEP_SECONDS, UTC)


def _mac(secret: str, session_id: uuid.UUID, window: int) -> str:
    digest = hmac.new(
        secret.encode(), f"{session_id}:{window}".encode(), hashlib.sha256
    ).digest()
    return _b64(digest[:MAC_BYTES])


def issue(secret: str, session_id: uuid.UUID, now: datetime) -> tuple[str, datetime]:
    """The token to show now, and when the screen should fetch the next one."""
    window = window_of(now)
    token = f"{_b64(session_id.bytes)}.{window}.{_mac(secret, session_id, window)}"
    return token, rotates_at(window)


def parse(token: str) -> QrToken | None:
    if re.fullmatch(TOKEN_PATTERN, token) is None:
        return None
    sid, window, mac = token.split(".")
    try:
        return QrToken(uuid.UUID(bytes=_unb64(sid)), int(window), mac)
    except ValueError, binascii.Error:
        return None


def check(secret: str, token: QrToken, now: datetime) -> Verdict:
    """A forged or future token is invalid; a genuine one past its grace is expired."""
    expected = _mac(secret, token.session_id, token.window)
    if not hmac.compare_digest(expected, token.mac):
        return "invalid"
    current = window_of(now)
    if token.window > current:
        return "invalid"
    if current - token.window > GRACE_STEPS:
        return "expired"
    return "ok"

"""Rotating check-in QR tokens, on fixed clocks (no database)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from src.attendance.qr_rotation import (
    GRACE_STEPS,
    STEP_SECONDS,
    check,
    issue,
    parse,
    rotates_at,
    window_of,
)

SECRET = "session-secret-0123456789abcdef"
SESSION = uuid.uuid7()
START = datetime(2026, 12, 2, 8, 0, 0, tzinfo=UTC)


def later(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def test_token_carries_the_session_and_changes_each_window() -> None:
    first, first_rotates = issue(SECRET, SESSION, START)
    same, _ = issue(SECRET, SESSION, later(STEP_SECONDS - 1))
    second, _ = issue(SECRET, SESSION, later(STEP_SECONDS))

    parsed = parse(first)
    assert parsed is not None and parsed.session_id == SESSION
    assert first == same
    assert first != second
    assert first_rotates == rotates_at(window_of(START))
    assert first_rotates == later(STEP_SECONDS)


def test_token_counts_through_its_grace_and_then_expires() -> None:
    token = parse(issue(SECRET, SESSION, START)[0])
    assert token is not None
    last_good = later(STEP_SECONDS * (GRACE_STEPS + 1) - 1)

    assert check(SECRET, token, START) == "ok"
    assert check(SECRET, token, last_good) == "ok"
    assert check(SECRET, token, later(STEP_SECONDS * (GRACE_STEPS + 1))) == "expired"
    assert check(SECRET, token, later(3600)) == "expired"


def test_forged_or_future_tokens_are_invalid() -> None:
    real = parse(issue(SECRET, SESSION, START)[0])
    other_secret = parse(issue("another-secret-of-any-length", SESSION, START)[0])
    future = parse(issue(SECRET, SESSION, later(STEP_SECONDS * 2))[0])
    assert real is not None and other_secret is not None and future is not None

    assert check("wrong-secret", real, START) == "invalid"
    assert check(SECRET, other_secret, START) == "invalid"
    assert check(SECRET, future, START) == "invalid"


def test_changing_the_window_number_breaks_the_signature() -> None:
    token = issue(SECRET, SESSION, START)[0]
    sid, window, mac = token.split(".")
    replayed = parse(f"{sid}.{int(window) + 3}.{mac}")
    assert replayed is not None

    assert check(SECRET, replayed, later(STEP_SECONDS * 3)) == "invalid"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "x" * 32,
        f"{'A' * 22}.12.{'b' * 21}",
        f"{'A' * 22}.-1.{'b' * 22}",
        f"{'A' * 22}.1.{'b' * 22}.extra",
        f"{'A' * 21}*.1.{'b' * 22}",
    ],
)
def test_malformed_tokens_do_not_parse(text: str) -> None:
    assert parse(text) is None

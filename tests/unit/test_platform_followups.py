"""Unit tests for bulk moderation rules, expiry reminders, and report labels."""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

from src.notifications.delivery import SUBJECTS
from src.notifications.events import NOTIFICATION_TYPES
from src.platform_admin.bulk import NEEDS_REASON, PERMISSION, error_code, reason_error
from src.platform_admin.expiry import days_left
from src.platform_admin.report_targets import LABEL_LENGTH, excerpt


def test_suspend_and_hide_need_a_reason_of_five_characters() -> None:
    assert reason_error("suspend", None) == "string_too_short"
    assert reason_error("hide", "abcd") == "string_too_short"
    assert reason_error("hide", "  abcde  ") is None
    assert reason_error("verify", None) is None
    assert NEEDS_REASON == {"suspend", "hide"}


def test_every_bulk_action_has_a_permission() -> None:
    assert set(PERMISSION) == {
        "verify",
        "reject",
        "suspend",
        "unsuspend",
        "hide",
        "unhide",
    }


def test_error_code_reads_the_stable_detail() -> None:
    assert (
        error_code(HTTPException(409, "organization_deleted")) == "organization_deleted"
    )
    assert error_code(HTTPException(422, [{"type": "x"}])) == "validation_error"


def test_days_left_rounds_up_and_never_reaches_zero() -> None:
    now = datetime(2026, 12, 2, 10, tzinfo=UTC)
    assert days_left(now + timedelta(days=2, hours=1), now) == 3
    assert days_left(now + timedelta(hours=2), now) == 1


def test_the_expiry_notice_has_an_email_subject() -> None:
    assert "platform_role_expiring" in NOTIFICATION_TYPES
    assert "platform_role_expiring" in SUBJECTS


def test_excerpt_flattens_and_shortens_long_text() -> None:
    assert excerpt(None) is None
    assert excerpt("a\n  b") == "a b"
    long = excerpt("x" * 200)
    assert long is not None
    assert len(long) == LABEL_LENGTH
    assert long.endswith("...")

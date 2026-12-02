"""Unit tests for the platform rules that need no database."""

import uuid
from datetime import UTC, date, datetime, timedelta

from src.platform_admin.admins import grant_expiry_error
from src.platform_admin.exports import BOM, csv_text, safe_cell
from src.platform_admin.legal import checklist
from src.platform_admin.permissions import (
    ALL,
    MODERATOR_PERMISSIONS,
    SYSTEM_READ,
    USERS_SUSPEND,
)
from src.platform_admin.queries import vietnam_day_start
from src.platform_admin.trends import window_bounds
from src.platform_admin.users import suspension_error
from src.realtime.hub import Hub
from src.realtime.names import PLATFORM, PLATFORM_ID, parse_topic, platform_topic


def test_checklist_needs_a_name_and_one_identifier() -> None:
    ready = checklist(
        legal_name="Cong ty A",
        tax_code=None,
        license_number="GP-1",
        rep_name=None,
        tax_code_taken=False,
    )
    assert ready.ready and ready.identifier and not ready.representative

    blank = checklist(
        legal_name="  ",
        tax_code="",
        license_number=None,
        rep_name="B",
        tax_code_taken=False,
    )
    assert not blank.legal_name and not blank.identifier and not blank.ready


def test_checklist_is_not_ready_when_the_tax_code_is_taken() -> None:
    result = checklist(
        legal_name="Cong ty A",
        tax_code="0101",
        license_number=None,
        rep_name="B",
        tax_code_taken=True,
    )
    assert not result.tax_code_free and not result.ready


def test_grant_expiry_must_be_future_and_within_a_year() -> None:
    now = datetime(2026, 12, 2, tzinfo=UTC)
    assert grant_expiry_error(None, now) is None
    assert grant_expiry_error(now + timedelta(days=30), now) is None
    assert grant_expiry_error(now, now) == "expires_at_past"
    assert grant_expiry_error(now + timedelta(days=400), now) == "expires_at_too_far"


def test_suspension_rules() -> None:
    def check(**kwargs: object) -> str | None:
        base = {"target_status": "active", "suspend": True, "is_self": False}
        return suspension_error(**{**base, "is_staff": False, **kwargs})  # type: ignore[arg-type]

    assert check() is None
    assert check(is_self=True) == "platform_cannot_suspend_self"
    assert check(is_staff=True) == "platform_user_protected"
    assert check(target_status="suspended") == "user_already_suspended"
    assert check(target_status="deleted") == "user_deleted"
    assert check(suspend=False) == "user_not_suspended"
    assert check(suspend=False, target_status="suspended") is None


def test_csv_cells_cannot_start_a_formula() -> None:
    assert safe_cell("=SUM(A1)") == "'=SUM(A1)"
    assert safe_cell("+84 912") == "'+84 912"
    assert safe_cell("@cmd") == "'@cmd"
    assert safe_cell("CLB A") == "CLB A"
    assert safe_cell(None) == ""
    assert safe_cell(3) == "3"


def test_csv_text_has_a_bom_header_and_crlf_rows() -> None:
    body = csv_text(("name", "members"), [("CLB, A", 2)])
    assert body.startswith(BOM)
    assert body[len(BOM) :] == 'name,members\r\n"CLB, A",2\r\n'


def test_vietnam_days_start_at_17_utc_the_day_before() -> None:
    assert vietnam_day_start(date(2026, 12, 2)) == datetime(2026, 12, 1, 17, tzinfo=UTC)


def test_window_bounds_cover_two_equal_windows() -> None:
    previous, current, end = window_bounds(date(2026, 12, 2), 7)
    assert end - current == timedelta(days=7)
    assert current - previous == timedelta(days=7)
    assert end == datetime(2026, 12, 2, 17, tzinfo=UTC)


def test_platform_topic_round_trips() -> None:
    assert parse_topic(platform_topic()) == (PLATFORM, PLATFORM_ID)
    assert parse_topic(f"{PLATFORM}:{uuid.uuid4()}") is not None


def test_moderators_cannot_lock_accounts_or_read_system_health() -> None:
    assert USERS_SUSPEND not in MODERATOR_PERMISSIONS
    assert SYSTEM_READ not in MODERATOR_PERMISSIONS
    assert MODERATOR_PERMISSIONS < ALL


def test_hub_counts_start_at_zero() -> None:
    assert Hub().counts() == (0, 0, 0)

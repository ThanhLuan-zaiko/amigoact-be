"""Pure helpers behind the organization CSV exports (no database)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from src.attendance.exports import (
    PENDING,
    VERIFIED,
    attendance_states,
    export_name,
    registration_row,
)
from src.models.activities import ActivitySlot, Registration
from src.models.auth import User


def test_attendance_states_prefer_any_verified_record() -> None:
    scanned, typed, confirmed = uuid.uuid7(), uuid.uuid7(), uuid.uuid7()
    manager = uuid.uuid7()

    states = attendance_states(
        [
            (typed, "manual", None),
            (scanned, "manual", None),
            (scanned, "qr", None),
            (confirmed, "manual", manager),
            (confirmed, "manual", None),
        ]
    )

    assert states == {scanned: VERIFIED, typed: PENDING, confirmed: VERIFIED}


def test_registration_row_keeps_column_order_and_blanks() -> None:
    moment = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
    with_shift = Registration(
        student=User(full_name="Nguyen Van A", email="a@example.com"),
        slot=ActivitySlot(title="Ca sang"),
        status="attended",
        registered_at=moment,
    )
    whole = Registration(
        student=User(full_name="Tran Thi B", email="b@example.com"),
        status="waitlisted",
        registered_at=moment,
    )

    full = registration_row(
        with_shift, VERIFIED, Decimal("4.50"), ("AMG-1234", "issued")
    )
    empty = registration_row(whole, None, None, None)

    assert full == (
        "Nguyen Van A",
        "attended",
        "Ca sang",
        moment,
        "verified",
        Decimal("4.50"),
        "AMG-1234",
        "issued",
    )
    assert empty == ("Tran Thi B", "waitlisted", None, moment, None, None, None, None)


def test_export_name_carries_the_range() -> None:
    name = export_name("volunteer-hours", date(2026, 1, 1), date(2026, 6, 30))

    assert name == "volunteer-hours-20260101-20260630"

"""CSV exports for an organization's managers: one activity's registrations, and the
organization's volunteer hours over a date range.

Like the screens they mirror, they show names only, never email or phone numbers.
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from src.attendance import stats_queries as q
from src.attendance.stats_rules import MONTH
from src.csv_export import Cell, csv_text
from src.models.activities import Registration
from src.models.attendance import AttendanceRecord
from src.models.attendance import VolunteerHourLedger as Ledger
from src.models.auth import User
from src.models.certificates import Certificate

EXPORT_LIMIT = 5000
VERIFIED = "verified"
PENDING = "pending"

REGISTRATION_COLUMNS = (
    "full_name",
    "registration_status",
    "shift",
    "registered_at",
    "attendance",
    "activity_hours",
    "certificate_serial",
    "certificate_status",
)
HOURS_COLUMNS = (
    "full_name",
    "activities",
    "awarded_hours",
    "adjusted_hours",
    "total_hours",
)


def attendance_states(
    rows: Iterable[tuple[uuid.UUID, str, uuid.UUID | None]],
) -> dict[uuid.UUID, str]:
    """Each registration's check-in state, from (registration, method, verifier) rows.

    A scanned QR or a confirmed typed code counts as verified; a typed code still
    waiting for a manager is pending. Registrations without a record are left out.
    """
    states: dict[uuid.UUID, str] = {}
    for registration_id, method, verified_by in rows:
        if method == "qr" or verified_by is not None:
            states[registration_id] = VERIFIED
        else:
            states.setdefault(registration_id, PENDING)
    return states


def registration_row(
    registration: Registration,
    attendance: str | None,
    hours: Decimal | None,
    certificate: tuple[str, str] | None,
) -> tuple[Cell, ...]:
    serial, certificate_status = certificate or (None, None)
    return (
        registration.student.full_name,
        registration.status,
        registration.slot.title if registration.slot else None,
        registration.registered_at,
        attendance,
        hours,
        serial,
        certificate_status,
    )


def registrations_csv(db: Session, activity_id: uuid.UUID) -> str:
    """Every registration of the activity, oldest first, in any status."""
    registrations = db.scalars(
        select(Registration)
        .where(Registration.activity_id == activity_id)
        .options(joinedload(Registration.student), joinedload(Registration.slot))
        .order_by(Registration.registered_at, Registration.registration_id)
        .limit(EXPORT_LIMIT)
    ).all()
    attendance = attendance_states(
        db.execute(
            select(
                AttendanceRecord.registration_id,
                AttendanceRecord.method,
                AttendanceRecord.verified_by,
            ).where(AttendanceRecord.activity_id == activity_id)
        ).all()
    )
    # Hours belong to the person, so several shifts of one person share the total.
    hours: dict[uuid.UUID, Decimal] = {
        student_id: total
        for student_id, total in db.execute(
            select(Ledger.student_id, func.sum(Ledger.hours))
            .where(Ledger.activity_id == activity_id, q.APPROVED_ENTRY)
            .group_by(Ledger.student_id)
        )
    }
    certificates = {
        student_id: (serial, status)
        for student_id, serial, status in db.execute(
            select(
                Certificate.student_id, Certificate.serial_no, Certificate.status
            ).where(Certificate.activity_id == activity_id)
        )
    }
    return csv_text(
        REGISTRATION_COLUMNS,
        (
            registration_row(
                registration,
                attendance.get(registration.registration_id),
                hours.get(registration.student_id),
                certificates.get(registration.student_id),
            )
            for registration in registrations
        ),
    )


def org_hours_csv(
    db: Session, org_id: uuid.UUID, *, start: date | None, end: date | None
) -> tuple[str, date, date]:
    """Each volunteer's hours in the range, most first. Same range rules as the stats."""
    owned: list[Any] = [Ledger.org_id == org_id, q.APPROVED_ENTRY]
    first, last = q.checked_range(db, owned, start=start, end=end, bucket=MONTH)
    total = func.sum(Ledger.hours)
    rows = db.execute(
        q.ledger_select(
            User.full_name,
            func.count(func.distinct(Ledger.activity_id)),
            q.AWARDED,
            q.ADJUSTED,
            total,
        )
        .join(User, User.id == Ledger.student_id)
        .where(*q.within(owned, first, last))
        .group_by(User.id, User.full_name)
        .order_by(total.desc(), User.full_name)
        .limit(EXPORT_LIMIT)
    ).all()
    lines: list[tuple[Cell, ...]] = [tuple(row) for row in rows]
    return csv_text(HOURS_COLUMNS, lines), first, last


def export_name(prefix: str, first: date | datetime, last: date | datetime) -> str:
    return f"{prefix}-{first:%Y%m%d}-{last:%Y%m%d}"

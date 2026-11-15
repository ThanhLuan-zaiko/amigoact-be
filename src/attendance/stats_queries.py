"""Query pieces shared by the volunteer and the organization hour statistics.

An entry belongs to the day its activity started, in Vietnam time, like its term.
An entry without an activity uses the day it was recorded. Only approved entries
count.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Select, Text, case, cast, func, literal_column, select
from sqlalchemy.orm import Session

from src.activities.rules import APPROVED, ATTENDED, COMPLETED
from src.attendance.hours import ADJUSTMENT_SOURCE
from src.attendance.schemas import TermHours
from src.attendance.stats_rules import (
    MAX_PERIODS,
    Bucket,
    RangeError,
    attendance_rate,
    fill_series,
    resolve_range,
    today_in_vietnam,
)
from src.attendance.stats_schemas import AttendanceSummary, PeriodHours
from src.models.activities import Activity, Registration
from src.models.attendance import VolunteerHourLedger as Ledger
from src.validation import validation_failure

# Constants written into the SQL, so GROUP BY sees the same expression as SELECT.
ZONE = literal_column("'Asia/Ho_Chi_Minh'", Text)
LOCAL_MOMENT = func.timezone(ZONE, func.coalesce(Activity.start_at, Ledger.recorded_at))
ENTRY_DAY = cast(LOCAL_MOMENT, Date)
ACTIVITY_DAY = cast(func.timezone(ZONE, Activity.start_at), Date)
IS_ADJUSTMENT = Ledger.source == ADJUSTMENT_SOURCE
ADJUSTED = func.coalesce(func.sum(case((IS_ADJUSTMENT, Ledger.hours), else_=0)), 0)
AWARDED = func.coalesce(func.sum(case((IS_ADJUSTMENT, 0), else_=Ledger.hours)), 0)
APPROVED_ENTRY = Ledger.status == APPROVED


def ledger_select(*columns: Any) -> Select[Any]:
    """Ledger rows with their activity, which gives each row its day."""
    return (
        select(*columns)
        .select_from(Ledger)
        .outerjoin(Activity, Activity.id == Ledger.activity_id)
    )


def _period(bucket: Bucket) -> Any:
    if bucket not in MAX_PERIODS:  # pragma: no cover - the routes only pass these
        raise ValueError(bucket)
    return cast(
        func.date_trunc(literal_column(f"'{bucket}'", Text), LOCAL_MOMENT), Date
    )


def checked_range(
    db: Session,
    conditions: list[Any],
    *,
    start: date | None,
    end: date | None,
    bucket: Bucket,
) -> tuple[date, date]:
    """Fill in the range from the first entry and today, or refuse it as a query error."""
    first: date | None = db.scalar(
        ledger_select(func.min(ENTRY_DAY)).where(*conditions)
    )
    try:
        return resolve_range(
            start, end, bucket=bucket, first_entry=first, today=today_in_vietnam()
        )
    except RangeError as error:
        raise validation_failure({error.field: error.code}, "query") from error


def within(conditions: list[Any], start: date, end: date) -> list[Any]:
    return [*conditions, ENTRY_DAY.between(start, end)]


def series(
    db: Session, conditions: list[Any], start: date, end: date, bucket: Bucket
) -> list[PeriodHours]:
    period = _period(bucket)
    rows = db.execute(
        ledger_select(period, AWARDED, ADJUSTED).where(*conditions).group_by(period)
    ).all()
    found = {
        day: (Decimal(awarded), Decimal(adjusted)) for day, awarded, adjusted in rows
    }
    return [
        PeriodHours(period=day, awarded=float(awarded), adjusted=float(adjusted))
        for day, awarded, adjusted in fill_series(found, start, end, bucket)
    ]


def by_term(db: Session, conditions: list[Any]) -> list[TermHours]:
    rows = db.execute(
        ledger_select(Ledger.term, func.sum(Ledger.hours))
        .where(*conditions)
        .group_by(Ledger.term)
        .order_by(Ledger.term.desc())
    ).all()
    return [TermHours(term=term or "", hours=float(hours)) for term, hours in rows]


def attendance(
    db: Session, conditions: list[Any], start: date, end: date
) -> AttendanceSummary:
    """Registrations of finished activities in the range.

    A person who never came keeps an approved registration after completion.
    """
    rows = db.execute(
        select(Registration.status, func.count())
        .join(Activity, Activity.id == Registration.activity_id)
        .where(
            *conditions,
            Registration.status.in_((ATTENDED, APPROVED)),
            Activity.status == COMPLETED,
            ACTIVITY_DAY.between(start, end),
        )
        .group_by(Registration.status)
    ).all()
    counts: dict[str, int] = {state: count for state, count in rows}
    attended, absent = counts.get(ATTENDED, 0), counts.get(APPROVED, 0)
    return AttendanceSummary(
        attended=attended, absent=absent, rate=attendance_rate(attended, absent)
    )

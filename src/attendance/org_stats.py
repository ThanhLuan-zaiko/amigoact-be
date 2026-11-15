"""Hour statistics for one organization, for people with attendance.hours."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.attendance import stats_queries as q
from src.attendance.stats_rules import TOP_VOLUNTEERS, ZERO, Bucket, split_top
from src.attendance.stats_schemas import (
    ActivityHours,
    OrgHourStats,
    OrgHourTotals,
    VolunteerHours,
)
from src.models.activities import Activity
from src.models.attendance import VolunteerHourLedger as Ledger
from src.models.auth import User


def _totals(db: Session, conditions: list[Any]) -> OrgHourTotals:
    awarded, adjusted, adjustments, activities, volunteers = db.execute(
        q.ledger_select(
            q.AWARDED,
            q.ADJUSTED,
            func.count().filter(q.IS_ADJUSTMENT),
            func.count(func.distinct(Ledger.activity_id)),
            func.count(func.distinct(Ledger.student_id)),
        ).where(*conditions)
    ).one()
    return OrgHourTotals(
        total=float(awarded + adjusted),
        awarded=float(awarded),
        adjusted=float(adjusted),
        adjustments=adjustments,
        activities=activities,
        volunteers=volunteers,
    )


def _by_activity(
    db: Session, conditions: list[Any]
) -> tuple[list[ActivityHours], float]:
    rows = db.execute(
        q.ledger_select(Ledger.activity_id, Activity.title, func.sum(Ledger.hours))
        .where(*conditions)
        .group_by(Ledger.activity_id, Activity.title)
    ).all()
    top, rest = split_top([((key, title), hours) for key, title, hours in rows])
    items = [
        ActivityHours(activity_id=key, title=title, hours=float(hours))
        for (key, title), hours in top
        if hours != ZERO
    ]
    return items, float(rest)


def _top_volunteers(db: Session, conditions: list[Any]) -> list[VolunteerHours]:
    total = func.sum(Ledger.hours)
    rows = db.execute(
        q.ledger_select(User.id, User.full_name, total)
        .join(User, User.id == Ledger.student_id)
        .where(*conditions)
        .group_by(User.id, User.full_name)
        .having(total > 0)
        .order_by(total.desc(), User.full_name)
        .limit(TOP_VOLUNTEERS)
    ).all()
    return [
        VolunteerHours(user_id=user_id, full_name=name, hours=float(hours))
        for user_id, name, hours in rows
    ]


def org_hour_stats(
    db: Session,
    org_id: uuid.UUID,
    *,
    start: date | None,
    end: date | None,
    bucket: Bucket,
) -> OrgHourStats:
    owned: list[Any] = [Ledger.org_id == org_id, q.APPROVED_ENTRY]
    first, last = q.checked_range(db, owned, start=start, end=end, bucket=bucket)
    in_range = q.within(owned, first, last)
    activities, other = _by_activity(db, in_range)
    return OrgHourStats(
        start=first,
        end=last,
        bucket=bucket,
        totals=_totals(db, in_range),
        series=q.series(db, in_range, first, last, bucket),
        by_activity=activities,
        other_activities=other,
        top_volunteers=_top_volunteers(db, in_range),
        by_term=q.by_term(db, in_range),
        attendance=q.attendance(db, [Activity.org_id == org_id], first, last),
    )

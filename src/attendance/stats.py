"""Hour statistics for one volunteer, summed straight from the ledger."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.attendance import stats_queries as q
from src.attendance.stats_rules import ZERO, Bucket, split_top
from src.attendance.stats_schemas import HourTotals, MyHourStats, OrganizationHours
from src.models.activities import Activity, Registration
from src.models.attendance import VolunteerHourLedger as Ledger
from src.models.organizations import Organization


def _totals(db: Session, conditions: list[Any]) -> HourTotals:
    awarded, adjusted, activities, organizations = db.execute(
        q.ledger_select(
            q.AWARDED,
            q.ADJUSTED,
            func.count(func.distinct(Ledger.activity_id)),
            func.count(func.distinct(Ledger.org_id)),
        ).where(*conditions)
    ).one()
    return HourTotals(
        total=float(awarded + adjusted),
        awarded=float(awarded),
        adjusted=float(adjusted),
        activities=activities,
        organizations=organizations,
    )


def _by_organization(
    db: Session, conditions: list[Any]
) -> tuple[list[OrganizationHours], float]:
    rows = db.execute(
        q.ledger_select(Ledger.org_id, Organization.name, func.sum(Ledger.hours))
        .outerjoin(Organization, Organization.id == Ledger.org_id)
        .where(*conditions)
        .group_by(Ledger.org_id, Organization.name)
    ).all()
    top, rest = split_top([((org_id, name), hours) for org_id, name, hours in rows])
    items = [
        OrganizationHours(org_id=org_id, name=name, hours=float(hours))
        for (org_id, name), hours in top
        if hours != ZERO
    ]
    return items, float(rest)


def my_hour_stats(
    db: Session,
    user_id: uuid.UUID,
    *,
    start: date | None,
    end: date | None,
    bucket: Bucket,
    org_id: uuid.UUID | None,
) -> MyHourStats:
    owned: list[Any] = [Ledger.student_id == user_id, q.APPROVED_ENTRY]
    registrations: list[Any] = [Registration.student_id == user_id]
    if org_id is not None:
        owned.append(Ledger.org_id == org_id)
        registrations.append(Activity.org_id == org_id)
    first, last = q.checked_range(db, owned, start=start, end=end, bucket=bucket)
    in_range = q.within(owned, first, last)
    organizations, other = _by_organization(db, in_range)
    return MyHourStats(
        start=first,
        end=last,
        bucket=bucket,
        totals=_totals(db, in_range),
        series=q.series(db, in_range, first, last, bucket),
        by_organization=organizations,
        other_organizations=other,
        by_term=q.by_term(db, in_range),
        attendance=q.attendance(db, registrations, first, last),
    )

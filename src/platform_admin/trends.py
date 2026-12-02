"""How platform totals moved over a window of Vietnam days."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Date, Text, cast, func, literal_column, select
from sqlalchemy.orm import Session

from src.attendance.stats_rules import today_in_vietnam
from src.models.activities import Activity
from src.models.auth import User
from src.models.organizations import Organization
from src.platform_admin.audit import day_series
from src.platform_admin.schemas import (
    PlatformTrends,
    TrendDay,
    TrendMetric,
)

VIETNAM = timedelta(hours=7)
ZONE = literal_column("'Asia/Ho_Chi_Minh'", Text)


def window_bounds(today: date, days: int) -> tuple[datetime, datetime, datetime]:
    """UTC instants for the previous window start, the current window start, and the
    end of today, where both windows are `days` whole days in Vietnam time."""

    def start_of(day: date) -> datetime:
        return datetime.combine(day, time.min, tzinfo=UTC) - VIETNAM

    current = today - timedelta(days=days - 1)
    previous = current - timedelta(days=days)
    return start_of(previous), start_of(current), start_of(today + timedelta(days=1))


def _count_between(
    db: Session, column: Any, where: list[Any], start: datetime, stop: datetime
) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(column.class_)
            .where(column >= start, column < stop, *where)
        )
        or 0
    )


def trends(db: Session, days: int) -> PlatformTrends:
    today = today_in_vietnam()
    previous_start, current_start, end = window_bounds(today, days)
    sources: dict[str, tuple[Any, list[Any]]] = {
        "users": (User.created_at, [User.status != "deleted"]),
        "organizations": (Organization.created_at, []),
        "activities": (Activity.created_at, [Activity.deleted_at.is_(None)]),
    }
    metrics: dict[str, TrendMetric] = {}
    per_day: dict[str, dict[date, int]] = {}
    for key, (column, where) in sources.items():
        metrics[key] = TrendMetric(
            current=_count_between(db, column, where, current_start, end),
            previous=_count_between(db, column, where, previous_start, current_start),
        )
        day = cast(func.timezone(ZONE, column), Date)
        rows = db.execute(
            select(day, func.count())
            .where(column >= current_start, column < end, *where)
            .group_by(day)
        ).all()
        per_day[key] = {row[0]: row[1] for row in rows}
    oldest = db.scalar(
        select(func.min(Organization.created_at)).where(
            Organization.deleted_at.is_(None), Organization.legal_status == "pending"
        )
    )
    return PlatformTrends(
        days=days,
        users=metrics["users"],
        organizations=metrics["organizations"],
        activities=metrics["activities"],
        by_day=[
            TrendDay(
                day=day,
                users=per_day["users"].get(day, 0),
                organizations=per_day["organizations"].get(day, 0),
                activities=per_day["activities"].get(day, 0),
            )
            for day in day_series(today, days)
        ],
        oldest_pending_at=oldest,
    )

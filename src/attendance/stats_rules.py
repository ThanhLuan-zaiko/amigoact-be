"""Pure helpers for the hour statistics. They need no database."""

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from src.attendance.rules import VIETNAM_OFFSET

Bucket = Literal["week", "month"]
WEEK: Bucket = "week"
MONTH: Bucket = "month"
# About three years of points in either bucket, so a chart stays readable.
MAX_PERIODS: dict[str, int] = {WEEK: 156, MONTH: 36}
TOP_LIMIT = 8
TOP_VOLUNTEERS = 10
RATE_DIGITS = 4
ZERO = Decimal("0.00")


class RangeError(Exception):
    """A time range the statistics cannot serve. `code` is the stable error code."""

    def __init__(self, field: str, code: str) -> None:
        super().__init__(code)
        self.field = field
        self.code = code


def today_in_vietnam(now: datetime | None = None) -> date:
    return ((now or datetime.now(UTC)).astimezone(UTC) + VIETNAM_OFFSET).date()


def period_start(day: date, bucket: Bucket) -> date:
    """Weeks start on Monday, like PostgreSQL date_trunc('week')."""
    if bucket == WEEK:
        return day - timedelta(days=day.weekday())
    return day.replace(day=1)


def next_period(start: date, bucket: Bucket) -> date:
    if bucket == WEEK:
        return start + timedelta(days=7)
    if start.month == 12:
        return date(start.year + 1, 1, 1)
    return date(start.year, start.month + 1, 1)


def period_count(start: date, end: date, bucket: Bucket) -> int:
    first, last = period_start(start, bucket), period_start(end, bucket)
    if bucket == WEEK:
        return (last - first).days // 7 + 1
    return (last.year - first.year) * 12 + last.month - first.month + 1


def earliest_start(end: date, bucket: Bucket) -> date:
    """The first day of the oldest period that still fits in MAX_PERIODS."""
    start = period_start(end, bucket)
    for _ in range(MAX_PERIODS[bucket] - 1):
        start = _previous_period(start, bucket)
    return start


def _previous_period(start: date, bucket: Bucket) -> date:
    if bucket == WEEK:
        return start - timedelta(days=7)
    if start.month == 1:
        return date(start.year - 1, 12, 1)
    return date(start.year, start.month - 1, 1)


def resolve_range(
    start: date | None,
    end: date | None,
    *,
    bucket: Bucket,
    first_entry: date | None,
    today: date,
) -> tuple[date, date]:
    """Fill in a missing end (today) or start (the first entry), then check the span.

    A start the caller left out is cut to MAX_PERIODS instead of refused, because
    "all time" should always work.
    """
    resolved_end = end or today
    if start is not None and start > resolved_end:
        raise RangeError("to", "range_invalid")
    if start is not None:
        if period_count(start, resolved_end, bucket) > MAX_PERIODS[bucket]:
            raise RangeError("from", "range_too_long")
        return start, resolved_end
    resolved_start = min(first_entry or resolved_end, resolved_end)
    return max(resolved_start, earliest_start(resolved_end, bucket)), resolved_end


def fill_series(
    rows: Mapping[date, tuple[Decimal, Decimal]],
    start: date,
    end: date,
    bucket: Bucket,
) -> list[tuple[date, Decimal, Decimal]]:
    """One point per period from start to end, with zeros where nothing was recorded."""
    points: list[tuple[date, Decimal, Decimal]] = []
    current, last = period_start(start, bucket), period_start(end, bucket)
    while current <= last:
        awarded, adjusted = rows.get(current, (ZERO, ZERO))
        points.append((current, awarded, adjusted))
        current = next_period(current, bucket)
    return points


def attendance_rate(attended: int, absent: int) -> float | None:
    """Share of finished registrations the person attended, or None with none yet."""
    finished = attended + absent
    if finished == 0:
        return None
    return round(attended / finished, RATE_DIGITS)


def split_top[Item](
    items: Sequence[tuple[Item, Decimal]], limit: int = TOP_LIMIT
) -> tuple[list[tuple[Item, Decimal]], Decimal]:
    """Keep the largest items and sum the rest, so a chart shows "Other" once."""
    ordered = sorted(items, key=lambda item: item[1], reverse=True)
    rest = sum((hours for _, hours in ordered[limit:]), ZERO)
    return ordered[:limit], rest

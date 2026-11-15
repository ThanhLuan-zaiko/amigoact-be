from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from src.attendance.stats_rules import (
    MAX_PERIODS,
    MONTH,
    WEEK,
    RangeError,
    attendance_rate,
    earliest_start,
    fill_series,
    next_period,
    period_count,
    period_start,
    resolve_range,
    split_top,
    today_in_vietnam,
)
from src.validation import IsoDate

TODAY = date(2026, 11, 15)
D = Decimal


def test_weeks_start_on_monday_and_months_on_the_first() -> None:
    assert period_start(date(2026, 11, 15), WEEK) == date(2026, 11, 9)
    assert period_start(date(2026, 11, 9), WEEK) == date(2026, 11, 9)
    assert period_start(date(2026, 11, 15), MONTH) == date(2026, 11, 1)


def test_next_period_crosses_the_year() -> None:
    assert next_period(date(2026, 12, 1), MONTH) == date(2027, 1, 1)
    assert next_period(date(2026, 12, 28), WEEK) == date(2027, 1, 4)


def test_period_count_includes_both_ends() -> None:
    assert period_count(date(2026, 1, 31), date(2026, 3, 1), MONTH) == 3
    assert period_count(date(2026, 11, 9), date(2026, 11, 15), WEEK) == 1
    assert period_count(date(2026, 11, 15), date(2026, 11, 16), WEEK) == 2


def test_today_follows_vietnam_time() -> None:
    late_utc = datetime(2026, 11, 15, 18, tzinfo=UTC)
    assert today_in_vietnam(late_utc) == date(2026, 11, 16)
    assert today_in_vietnam(datetime(2026, 11, 15, 16, 59, tzinfo=UTC)) == TODAY


def test_earliest_start_keeps_the_period_limit() -> None:
    for bucket in (WEEK, MONTH):
        start = earliest_start(TODAY, bucket)
        assert period_count(start, TODAY, bucket) == MAX_PERIODS[bucket]


def test_missing_end_is_today_and_missing_start_is_the_first_entry() -> None:
    first = date(2026, 3, 4)
    assert resolve_range(None, None, bucket=MONTH, first_entry=first, today=TODAY) == (
        first,
        TODAY,
    )
    assert resolve_range(None, None, bucket=MONTH, first_entry=None, today=TODAY) == (
        TODAY,
        TODAY,
    )


def test_all_time_is_cut_to_the_period_limit_instead_of_refused() -> None:
    start, end = resolve_range(
        None, None, bucket=WEEK, first_entry=date(2010, 1, 1), today=TODAY
    )
    assert end == TODAY
    assert period_count(start, end, WEEK) == MAX_PERIODS[WEEK]


def test_start_after_end_is_refused() -> None:
    with pytest.raises(RangeError) as caught:
        resolve_range(
            date(2026, 5, 2),
            date(2026, 5, 1),
            bucket=MONTH,
            first_entry=None,
            today=TODAY,
        )
    assert (caught.value.field, caught.value.code) == ("to", "range_invalid")


def test_explicit_range_longer_than_the_limit_is_refused() -> None:
    with pytest.raises(RangeError) as caught:
        resolve_range(
            date(2020, 1, 1), TODAY, bucket=MONTH, first_entry=None, today=TODAY
        )
    assert (caught.value.field, caught.value.code) == ("from", "range_too_long")


def test_series_has_a_point_for_every_period() -> None:
    rows = {date(2026, 9, 1): (D("4.50"), D("-1.00"))}
    series = fill_series(rows, date(2026, 8, 20), date(2026, 10, 2), MONTH)
    assert series == [
        (date(2026, 8, 1), D("0.00"), D("0.00")),
        (date(2026, 9, 1), D("4.50"), D("-1.00")),
        (date(2026, 10, 1), D("0.00"), D("0.00")),
    ]


def test_attendance_rate_handles_no_finished_registration() -> None:
    assert attendance_rate(0, 0) is None
    assert attendance_rate(2, 1) == 0.6667
    assert attendance_rate(3, 0) == 1.0


def test_split_top_sums_the_rest() -> None:
    items = [(name, D(hours)) for name, hours in [("a", "1"), ("b", "5"), ("c", "2")]]
    top, rest = split_top(items, limit=2)
    assert [name for name, _ in top] == ["b", "c"]
    assert rest == D("1")


@pytest.mark.parametrize("value", ["2026-11-15"])
def test_iso_date_accepts_a_plain_date(value: str) -> None:
    assert TypeAdapter(IsoDate).validate_python(value) == TODAY


@pytest.mark.parametrize(
    "value", ["1763164800", "2026-11-15T00:00:00", "2026-02-30", "15/11/2026", 20261115]
)
def test_iso_date_refuses_anything_else(value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        TypeAdapter(IsoDate).validate_python(value)
    assert caught.value.errors()[0]["type"] == "date_invalid"


def test_split_top_keeps_eight_by_default() -> None:
    items = [(str(index), D(index)) for index in range(1, 11)]
    top, rest = split_top(items)
    assert len(top) == 8
    assert rest == D(3)

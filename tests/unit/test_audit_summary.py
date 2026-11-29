"""Unit tests for the pure date logic behind the audit log summary."""

from datetime import date

from src.platform_admin.audit import day_series


def test_single_day_is_today() -> None:
    assert day_series(date(2026, 11, 29), 1) == [date(2026, 11, 29)]


def test_window_ends_today_and_counts_back() -> None:
    series = day_series(date(2026, 11, 29), 7)
    assert len(series) == 7
    assert series[0] == date(2026, 11, 23)
    assert series[-1] == date(2026, 11, 29)


def test_window_crosses_a_month_boundary() -> None:
    series = day_series(date(2026, 3, 2), 5)
    assert series == [
        date(2026, 2, 26),
        date(2026, 2, 27),
        date(2026, 2, 28),
        date(2026, 3, 1),
        date(2026, 3, 2),
    ]

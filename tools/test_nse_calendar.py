"""Tests for nse_calendar — Trading_Bramha-99o.

What is pinned:

  * the yearly refresh duty is a BUILD GATE: the current year must be covered,
    and a tentative year cannot survive into March (the circular lands in
    December; anything still tentative in spring is stale data, not a guess);
  * holidays remove sessions, weekends remove sessions, Muhurat adds one;
  * session_date() keys 'today' to the NSE session, not the machine date —
    the ET/IST skew this module exists to kill.
"""
from datetime import date, datetime, time

import pytest

import nse_calendar as cal


def test_current_year_is_covered():
    cov = cal.coverage()
    assert cov.get(datetime.now(cal.IST).year) != "missing", (
        "NSE holiday data does not cover the current year — update "
        "nse_calendar.HOLIDAYS from the exchange circular"
    )


def test_tentative_year_does_not_outlive_march():
    """A 'tentative' year past Feb means the circular refresh was skipped."""
    if datetime.now(cal.IST).month > 2:
        assert cal.coverage()[datetime.now(cal.IST).year] == "official", (
            "current-year holiday data is still tentative in "
            f"{datetime.now(cal.IST).strftime('%B')} — publish the official list"
        )


def test_weekday_holiday_is_not_a_trading_day():
    # 2026-10-02 Gandhi Jayanti is a Friday.
    assert date(2026, 10, 2).weekday() == 4
    assert cal.is_trading_day(date(2026, 10, 2)) is False
    assert cal.holiday_name(date(2026, 10, 2)) == "Mahatma Gandhi Jayanti"


def test_weekend_is_not_a_trading_day():
    # 2026-10-03 Saturday.
    assert cal.is_trading_day(date(2026, 10, 3)) is False


def test_muhurat_sunday_is_a_session():
    # Diwali-Laxmi-Pujan Muhurat, Sunday 2026-11-08.
    assert date(2026, 11, 8).weekday() == 6
    assert cal.is_trading_day(date(2026, 11, 8)) is True


def test_unknown_hours_session_is_not_open():
    # Muhurat hours were never published; the watcher must stay quiet, not
    # poll blindly all evening.
    assert cal.is_session_open(datetime(2026, 11, 8, 18, 0, tzinfo=cal.IST)) is False


def test_regular_session_window():
    assert cal.is_session_open(datetime(2026, 10, 1, 10, 0, tzinfo=cal.IST)) is True
    assert cal.is_session_open(datetime(2026, 10, 1, 16, 0, tzinfo=cal.IST)) is False
    # Same wall-clock minute on a holiday is closed.
    assert cal.is_session_open(datetime(2026, 10, 2, 10, 0, tzinfo=cal.IST)) is False


def test_session_date_before_close_is_today():
    # 10:00 IST on a trading day -> today's session.
    assert cal.session_date(datetime(2026, 10, 1, 10, 0, tzinfo=cal.IST)) == date(2026, 10, 1)


def test_session_date_after_close_is_last_session():
    # 16:00 IST Thursday -> Thursday's session (close was 15:30).
    assert cal.session_date(datetime(2026, 10, 1, 16, 0, tzinfo=cal.IST)) == date(2026, 10, 1)
    # 10:00 IST Friday -> still Thursday's completed session.
    assert cal.session_date(datetime(2026, 10, 2, 10, 0, tzinfo=cal.IST)) == date(2026, 10, 1)


def test_session_date_skips_holiday():
    # Saturday 2026-10-03 -> Friday 2026-10-02 is a HOLIDAY -> Thursday 10-01.
    assert cal.session_date(datetime(2026, 10, 3, 12, 0, tzinfo=cal.IST)) == date(2026, 10, 1)


def test_last_trading_day_walks_back_over_weekend_and_holiday():
    # Monday 2026-10-05's previous trading day: Fri 10-02 holiday, so Thu 10-01.
    assert cal.last_trading_day(date(2026, 10, 5)) == date(2026, 10, 1)


def test_prev_on_or_before_includes_self():
    assert cal.prev_trading_day_on_or_before(date(2026, 10, 1)) == date(2026, 10, 1)
    assert cal.prev_trading_day_on_or_before(date(2026, 10, 2)) == date(2026, 10, 1)


def test_next_trading_day_skips_holiday():
    # After Fri 2026-10-02 (holiday) comes Mon 2026-10-05.
    assert cal.next_trading_day(date(2026, 10, 1)) == date(2026, 10, 5)

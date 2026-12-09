#!/usr/bin/env python3
"""nse_calendar.py — the NSE trading-day calendar (Trading_Bramha-99o).

One source of truth for "did the NSE trade on this date", replacing the
weekday-only guesses scattered across the desk:

* ``snapshot_store.last_nse_close`` walked back to the previous *weekday* —
  correct 5 days a week, wrong on every holiday (a Diwali snapshot read fresh
  until the next weekday's close).
* ``dashboard_app._market_status`` said LIVE on holidays by its own admission.
* ``alert_watcher.js`` gated on weekday+clock only, so it polled all day on
  closed days.

── Data provenance ──────────────────────────────────────────────────────────
2026 is the OFFICIAL list, NSE circular CMTR71775 dated 2025-12-12 (equities),
plus the 2026-01-15 Maharashtra municipal-election closure published on
nseindia.com's holiday page. Muhurat trading 2026-11-08 (Sunday) is recorded
as a special session — timings were "to be notified", so the session is
marked half-day/unknown-hours rather than inventing them.

2027 is TENTATIVE (multiple independent trackers agree on ~10 weekday
closures; NSE had not published its circular as of 2026-12-08). It exists so
the calendar degrades gracefully into next year instead of going dark, and
``coverage()`` + the test suite make the yearly refresh a build failure, not
a silent drift.

── Refresh duty ─────────────────────────────────────────────────────────────
When NSE publishes the next circular (usually mid/late December), update
``HOLIDAYS`` and ``SPECIAL_SESSIONS`` below, then run
``py -3 tools/test_nse_calendar.py``. The coverage test fails if the current
calendar year is absent or entirely tentative past February.

API:
    now_ist()                  -> aware datetime in Asia/Kolkata
    session_date(now=None)     -> date of the most recent trading session
    is_trading_day(d)          -> bool (weekend False, holiday False,
                                  special session True)
    is_session_open(now=None)  -> bool, weekday special sessions count as open
                                  only inside their recorded window
    last_trading_day(d)        -> most recent trading day strictly before d
    coverage()                 -> {year: "official"|"tentative"|"missing"}
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

#: NSE equity-market holidays by calendar year -> {ISO date: description}.
#: Only WEEKDAY closures belong here; a holiday that lands on a Saturday or
#: Sunday costs no session and is omitted on purpose (it would be dead data).
HOLIDAYS: dict[int, dict[str, str]] = {
    2026: {
        # Official — NSE/CMTR/71775 (2025-12-12), plus the election closure
        # published on the exchange-communications holiday page.
        "2026-01-15": "Municipal Corporation Election - Maharashtra",
        "2026-01-26": "Republic Day",
        "2026-03-03":  "Holi",
        "2026-03-26":  "Shri Ram Navami",
        "2026-03-31":  "Shri Mahavir Jayanti",
        "2026-04-03":  "Good Friday",
        "2026-04-14":  "Dr. Baba Saheb Ambedkar Jayanti",
        "2026-05-01":  "Maharashtra Day",
        "2026-05-28":  "Bakri Id",
        "2026-06-26":  "Muharram",
        "2026-09-14":  "Ganesh Chaturthi",
        "2026-10-02":  "Mahatma Gandhi Jayanti",
        "2026-10-20":  "Dussehra",
        "2026-11-10":  "Diwali-Balipratipada",
        "2026-11-24":  "Prakash Gurpurb Sri Guru Nanak Dev",
        "2026-12-25":  "Christmas",
    },
    2027: {
        # TENTATIVE — NSE circular not yet published (expected ~Dec 2026).
        # Consensus of three trackers; verify against the circular when it
        # lands. Muhurat Diwali date also tentative.
        "2027-01-26": "Republic Day",
        "2027-03-10": "Id-ul-Fitr (Ramzan Eid)",
        "2027-03-22": "Holi",
        "2027-03-26": "Good Friday",
        "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
        "2027-04-15": "Shri Ram Navami",
        "2027-04-19": "Shri Mahavir Jayanti",
        "2027-05-17": "Bakri Id (Bakrid)",
        "2027-06-16": "Muharram",
        "2027-10-29": "Diwali Laxmi Pujan / Balipratipada",
    },
}

_YEAR_STATUS = {2026: "official", 2027: "tentative"}

#: Special (non-weekday) trading sessions -> {ISO date: (open, close) in IST,
#: or None when NSE has announced the session but not its hours}.
#: 2026-11-08 is Diwali-Laxmi-Pujan Muhurat Sunday; the circular said timings
#: would follow separately, so the window is honestly unknown — the date still
#: counts as a session for staleness/settlement purposes.
SPECIAL_SESSIONS: dict[str, tuple[Optional[time], Optional[time]]] = {
    "2026-11-08": (None, None),
}

NSE_OPEN = time(9, 15)
NSE_CLOSE = time(15, 30)


def now_ist() -> datetime:
    """Current time in Asia/Kolkata, always aware."""
    return datetime.now(IST)


def _holiday_map() -> dict[date, str]:
    out: dict[date, str] = {}
    for year_map in HOLIDAYS.values():
        for iso, desc in year_map.items():
            out[date.fromisoformat(iso)] = desc
    return out


_HOLIDAYS = _holiday_map()


def holiday_name(d: date) -> Optional[str]:
    """Holiday description if `d` is a recorded weekday closure, else None."""
    return _HOLIDAYS.get(d)


def is_trading_day(d: date) -> bool:
    """True when the NSE held a session on `d`.

    Weekends are False; recorded weekday holidays are False; recorded special
    sessions (Muhurat) are True even on a weekend.
    """
    iso = d.isoformat()
    if iso in SPECIAL_SESSIONS:
        return True
    if d.weekday() >= 5:
        return False
    return d not in _HOLIDAYS


def is_session_open(now: Optional[datetime] = None) -> bool:
    """True inside a regular NSE session right now (IST).

    Regular sessions: Mon–Fri, 09:15–15:30 IST, not a holiday. Special
    sessions count as open only inside their recorded window; a session with
    unknown hours (window None) is treated as NOT open for gating purposes —
    Muhurat hours are always a short evening window and the safe answer for an
    alert watcher is to stay quiet rather than poll blindly.
    """
    now_ist = (now or now_ist()).astimezone(IST)
    d = now_ist.date()
    t = now_ist.time()
    iso = d.isoformat()
    if iso in SPECIAL_SESSIONS:
        op, cl = SPECIAL_SESSIONS[iso]
        if op is None or cl is None:
            return False
        return op <= t <= cl
    if d.weekday() >= 5 or d in _HOLIDAYS:
        return False
    return NSE_OPEN <= t <= NSE_CLOSE


def last_trading_day(d: date) -> date:
    """Most recent trading day strictly before `d`."""
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def prev_trading_day_on_or_before(d: date) -> date:
    """Most recent trading day at or before `d` (d itself may be one)."""
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def next_trading_day(d: date) -> date:
    """First trading day strictly after `d`."""
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def session_date(now: Optional[datetime] = None) -> date:
    """The NSE session a piece of 'today' data belongs to.

    Before 15:30 IST on a trading day the current session is still forming,
    so data timestamped now belongs to *today*; after the close — or on a
    non-trading day — it belongs to the most recent completed session. This
    is the date jobs should key snapshots, ratings and digests on, in place
    of machine-local dates (which are US Eastern here and skew ~11h).
    """
    now_ist = (now or now_ist()).astimezone(IST)
    d = now_ist.date()
    if is_trading_day(d) and now_ist.time() < NSE_CLOSE:
        return d
    return prev_trading_day_on_or_before(d)


def coverage() -> dict[int, str]:
    """Per-year data status: 'official', 'tentative', or 'missing'.

    The test suite asserts the current year is not 'missing' and not
    'tentative' past February — the yearly circular refresh is a build gate.
    """
    this_year = now_ist().year
    years = set(HOLIDAYS) | {int(k[:4]) for k in SPECIAL_SESSIONS}
    out = {y: _YEAR_STATUS.get(y, "unofficial") for y in sorted(years)}
    out.setdefault(this_year, "missing")
    return out

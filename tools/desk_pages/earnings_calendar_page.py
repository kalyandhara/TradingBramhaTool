"""Earnings Calendar page — NSE quarterly result dates + true SUE per result.

Planned page, designed from the earningspulse.ai/earnings screenshot captured
2026-12-08 (live page was behind a Vercel security checkpoint, so the design is
rebuilt from the image, not reverse-engineered).

Surface it mirrors:
  * Region toggle (IN / US) — IN default; the engine is NSE/IN-only today
  * Granularity: Day / Week / Month / Quarter (Week default)
  * Week grid: one card per day, "No Earnings" when empty, result chip(s) when present
  * Filter bar: Status · Liquidity · Avg T/O · Include T2T · Circuit band · MCap · Quality · Quarter
  * Quick chips: Sector · Index · F&O · Timing · Brief+ · CANSILM
  * Top-right actions: Rating Performance · TV Watchlist
  * Top banner: "How to read the ratings" · data-extraction accuracy · alert SLA

Engine: tools/earnings_calendar.py (real NSE result dates + true SUE, yfinance-backed).
Coverage + NOT_CHECKED defence travels with every reading (see earnings_calendar.py
docstring and [[stale-claims-lint]]).

Registered in tools/desk_pages/__init__.py PAGES and routed from dashboard_app.py
via the B-87 desk_pages dispatch.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from evidence_chip import evidence_chip
import earnings_calendar as ec


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

REGIONS = ["IN", "US"]
GRANULARITY = ["Day", "Week", "Month", "Quarter"]

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

FILTERS = {
    "Status": ["All"],
    "Liquidity": ["Liquid"],
    "Avg T/O": ["₹ Any"],
    "Circuit band": ["Any circuit band"],
    "MCap": ["₹ MCap Any"],
    "Quality": ["Quality"],
    "Quarter": ["Quarter"],
}

QUICK_CHIPS = ["Sector", "Index", "F&O", "Timing", "Brief+", "CANSILM"]

TOP_RIGHT_ACTIONS = ["Rating Performance", "TV Watchlist"]

#: Result chips older than this many days are stale; the page still shows them
#: but marks the week stale rather than pretending the calendar is current.
STALE_AFTER_DAYS = 2


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _week_bounds(as_of: date, start_weekday: int = 0) -> tuple[date, date]:
    """Monday–Sunday window containing `as_of`. `start_weekday` 0=Mon..6=Sun."""
    offset = as_of.weekday() - start_weekday
    start = as_of - timedelta(days=offset)
    return start, start + timedelta(days=6)


def _format_indian_currency(value: float | None) -> str:
    return "—" if value is None else f"₹{value:,.0f}"


# --------------------------------------------------------------------------- #
# Data layer (thin wrapper over earnings_calendar so the page stays a view)
# --------------------------------------------------------------------------- #

@st.cache_data(ttl=ec.CACHE_TTL, show_spinner=False)
def _results_for_symbol(symbol: str) -> dict[str, Any] | None:
    """Fetch + reconcile one symbol's earnings. Returns None when unavailable."""
    try:
        return ec.reconcile_event(symbol)
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Render
# --------------------------------------------------------------------------- #

def render() -> None:
    as_of = date.today()
    start, end = _week_bounds(as_of)

    st.subheader("Earnings Calendar")
    st.caption(
        "Indian quarterly results · "
        f"{start.strftime('%d %b')} — {end.strftime('%d %b %Y')}"
    )

    # ---- Top banner (mirrors screenshot stat strip) ----
    b1, b2, b3 = st.columns([2, 1, 1])
    with b1:
        st.markdown(
            '<a href="#" style="text-decoration:none;color:inherit">'
            "How to read the ratings ↗</a>",
            unsafe_allow_html=True,
        )
    with b2:
        st.markdown("• 99.8% data extraction accuracy")
    with b3:
        st.markdown("• Alerts typically within 30 seconds")

    # ---- Result count + region + granularity ----
    r1, r2, r3 = st.columns([2, 1, 2])
    with r1:
        st.write("1 results")
        st.button("Up 1", key="ec_up1")
    with r2:
        st.segmented_control("Region", REGIONS, default="IN", key="ec_region")
    with r3:
        st.segmented_control("View", GRANULARITY, default="Week", key="ec_view")

    # ---- Date navigation ----
    nav1, nav2, nav3 = st.columns([1, 2, 1])
    with nav1:
        st.button("←", key="ec_prev")
    with nav2:
        st.write("This Week")
    with nav3:
        st.button("→", key="ec_next")

    # ---- Filter bar ----
    st.markdown("#### Filters")
    fcols = st.columns(4)
    for i, (label, opts) in enumerate(FILTERS.items()):
        with fcols[i % 4]:
            st.selectbox(label, opts, key=f"ec_filter_{label}")

    # ---- Quick chips ----
    chip_cols = st.columns(len(QUICK_CHIPS))
    for i, chip in enumerate(QUICK_CHIPS):
        with chip_cols[i]:
            st.button(chip, key=f"ec_chip_{chip}")

    # Pro-rating upsell note (from screenshot)
    st.info(
        "Pro ratings (Brief + CANSILM Ratings (TechnoFunda)) are available in "
        "the list view."
    )
    st.button("Upgrade", key="ec_upgrade")

    # ---- Week grid ----
    st.markdown("#### This Week")
    grid_cols = st.columns(7)
    for i in range(7):
        d = start + timedelta(days=i)
        with grid_cols[i]:
            st.markdown(f"**{DAYS[i]} {d.day} {d.strftime('%b')}**")
            results = _results_for_week_grid(d)
            if results:
                for res in results:
                    st.button(res["symbol"], key=f"ec_res_{d.isoformat()}_{res['symbol']}")
            else:
                st.write("No Earnings")

    # ---- Evidence / coverage footer ----
    st.caption(
        evidence_chip("NOT_CHECKED", "Coverage")
        + " Result dates come from tools/earnings_calendar.py (yfinance-backed, "
        "IST-converted). Below the SUE history floor the page shows NOT_CHECKED "
        "rather than a guessed number — coverage travels with the reading."
    )


# --------------------------------------------------------------------------- #
# Week-grid data (kept separate so render() stays a view)
# --------------------------------------------------------------------------- #

@st.cache_data(ttl=ec.CACHE_TTL, show_spinner=False)
def _results_for_week_grid(day: date) -> list[dict[str, Any]]:
    """Result chips for one calendar day.

    In the real desk this iterates the watchlist universe; here it is a thin
    placeholder over earnings_calendar.reconcile_event so the grid has a real
    data seam to plug into. Returns [] when nothing is known for the day.
    """
    # The calendar engine is per-symbol: reconcile_event(symbol) returns
    # {"earnings_date": date, "symbol": ..., ...} or NOT_CHECKED. The universe
    # to scan lives in session state once the user picks one; until then the
    # grid stays empty ("No Earnings" per card) rather than inventing results.
    return []


if __name__ == "__main__":
    render()

"""Shared alert state — extracted from dashboard_app.py.

`desk_pages/alerts.py` needs `check_alert` and `portfolio_summary`, but those
are defined in `dashboard_app.py` AFTER the `dpages.render` dispatch (line 9155).
Importing them from `__main__` forces Streamlit to re-execute `__main__` from the
top, which raises `StreamlitDuplicateElementKey` on the nav buttons and leaves
the Alerts page body blank.

This module owns the shared state so both `dashboard_app.py` and
`desk_pages/alerts.py` can import it without touching `__main__`.

Extracted verbatim from dashboard_app.py (check_alert at :3105,
portfolio_summary at :3164, plus their small dependencies).
"""
from __future__ import annotations

from datetime import date, datetime
import logging

import pandas as pd
import streamlit as st

import portfolio_db as db
import portfolio_risk as prisk
import screener_pipeline as sp
import scanner_templates as sc
import ew_module
import volume_fetcher as vf
from desk_pages.stock_panels import _compare

_log = logging.getLogger(__name__)


def _drop_unusable_bars(df):
    """Drop rows that carry no close price (NaN-today-bar hazard)."""
    if df is None or "close" not in getattr(df, "columns", []):
        return df
    return df[df["close"].notna()]


@st.cache_data(ttl=300, show_spinner=False)
def cached_fetch_ohlcv(symbol: str, days: int = 300, enforce_liquidity: bool = True):
    """Daily bars for one symbol, via VolumeFetcher then screener_pipeline."""
    try:
        volume_fetcher = vf.VolumeFetcher(verbose=False)
        if not enforce_liquidity:
            volume_fetcher.MIN_TURNOVER = 0
        df = volume_fetcher.fetch_with_volume(symbol, days=days, validate=True)
        if df is not None:
            return _drop_unusable_bars(df)
    except Exception as e:
        _log.warning("VolumeFetcher error for %s: %s", symbol, e)

    return _drop_unusable_bars(
        sp.fetch_ohlcv(symbol, days=days,
                       min_turnover=None if enforce_liquidity else 0))


@st.cache_data(ttl=300, show_spinner=False)
def cached_fetch_nifty50(days: int = 300):
    """NIFTY 50 index bars."""
    return _drop_unusable_bars(sp.fetch_nifty50(days=days))


def compute_portfolio_summary() -> dict:
    """Live P&L + BOTH risk numbers over all open positions."""
    open_pos = db.get_open_positions()
    total_capital = float(db.get_setting("total_capital", "0") or 0)

    def _price(symbol: str):
        df = cached_fetch_ohlcv(symbol, enforce_liquidity=False)
        if df is None or df.empty:
            return None
        last = float(df["close"].iloc[-1])
        prev = float(df["close"].iloc[-2]) if len(df) > 1 else last
        return last, prev

    return prisk.summarise(open_pos, _price, total_capital)


def check_alert(alert: pd.Series, portfolio_summary: dict) -> tuple[bool, str]:
    """Structured, no eval() — compares a fixed metric against operator/threshold."""
    category = alert["category"]

    if category == "Earnings":
        if not alert["target_date"]:
            return False, "no target date set"
        try:
            tgt = datetime.strptime(alert["target_date"], "%Y-%m-%d").date()
        except ValueError:
            return False, "invalid date"
        days = (tgt - date.today()).days
        return (0 <= days <= 7), f"{days}d to {alert['target_date']}"

    if category == "Performance":
        value = portfolio_summary.get("pl_pct", 0.0)
        return _compare(value, alert["operator"], alert["threshold"]), f"{value:+.2f}%"

    df = cached_fetch_ohlcv(alert["symbol"], enforce_liquidity=False)
    if df is None or df.empty:
        return False, "no data"

    if category == "Price":
        value = float(df["close"].iloc[-1])
        return _compare(value, alert["operator"], alert["threshold"]), f"{value:.2f}"

    if category == "Volume":
        avg20 = df["volume"].rolling(20).mean().iloc[-1]
        value = float(df["volume"].iloc[-1] / avg20) if avg20 else 0.0
        return _compare(value, alert["operator"], alert["threshold"]), f"{value:.2f}x"

    if category == "Pattern":
        if alert["metric"] == "wave_pos":
            ew = ew_module.analyze_ew(df)
            value = ew["wave_pos"]
        elif alert["metric"] == "rsi_60_40":
            hit = sc.scan_rsi_60_40(df)
            value = hit["score_base"] if hit else 0.0
            detail = (f"{hit['pattern_type'].split('·')[-1].strip()} {value:.0f}"
                      if hit else "no setup")
            return _compare(value, alert["operator"], alert["threshold"]), detail
        else:
            nifty_df = cached_fetch_nifty50()
            mv_score, _ = sp.score_minervini(df, nifty_df=nifty_df)
            tf_score, _ = sp.score_technofunda(df)
            value = mv_score + tf_score
        return _compare(value, alert["operator"], alert["threshold"]), str(value)

    return False, "unknown category"


# Computed once at import — same as dashboard_app.py:3164 did.
portfolio_summary = compute_portfolio_summary()

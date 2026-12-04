"""Shared data helpers for the desk: cached fetches, red flags, portfolio summary, alert checks.

Moved out of dashboard_app.py so desk pages can use them without importing the
monolith (importing dashboard_app re-runs the whole app inside a page's render).
dashboard_app re-imports every name here, so existing callers are unchanged.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

import pandas as pd
import streamlit as st

import browser_cookie_helper as bch
import stock_council as council
import ew_module
import fundamentals_deep as fdeep
import portfolio_db as db
import portfolio_risk as prisk
import red_flags as rflags
import scanner_templates as sc
import screener_pipeline as sp
import volume_fetcher as vf
from desk_pages.stock_panels import _compare

_log = logging.getLogger(__name__)


def _drop_unusable_bars(df):
    """Drop rows that carry no close price.

    During a live session yfinance returns a bar for TODAY with volume but NaN
    OHLC. A single NaN last close then poisons everything downstream at once:
    the price header renders ₹nan, `score_minervini` fails every comparison
    against it (0/8), the CANSLIM RS reads +nan%, and EW confidence collapses.

    This exact class of bug has been fixed three separate times downstream in
    this repo — `scan_pead`, `volume_profile`, and the Opportunity Hub momentum
    ranking each grew their own `dropna`. Doing it once at the fetch means every
    page inherits the fix instead of the next consumer rediscovering it.
    """
    if df is None or "close" not in getattr(df, "columns", []):
        return df
    return df[df["close"].notna()]


@st.cache_data(ttl=300, show_spinner=False)
def cached_fetch_ohlcv(symbol: str, days: int = 300, enforce_liquidity: bool = True):
    """Daily bars for one symbol, via VolumeFetcher then screener_pipeline.

    `enforce_liquidity=False` drops the 10-day average turnover floor. That
    floor belongs to SCANNING — it keeps names you cannot trade out of a
    2,000-symbol sweep — and both fetchers applied it to every caller, so a page
    that had been handed one symbol by name returned "no usable data" for a
    stock yfinance serves perfectly well. CENTUM reported as "not on yfinance"
    while the Opportunity Hub was linking to it, which is the same app refusing
    to open a door it just pointed at.

    Bar-count and NaN validation still apply either way: those say there is no
    data, not that the data is not worth scanning.

    ── When to pass enforce_liquidity=False (audited 2026-09-09) ──────────────
    **The floor is a SCAN filter.** Keep it ON where a symbol arrived from a
    sweep and the point is to exclude what cannot be traded. Turn it OFF
    wherever the symbol was NAMED — by the user, by a holding, by an alert, by a
    curated list — because there the page is refusing to price something it is
    already showing, and a blank row reads as "no data" rather than "filtered".

    Seven call sites were switched during that audit: portfolio valuation and
    the positions table (you already OWN it), alert evaluation (an alert that
    CANNOT fire looks exactly like one that has not fired), the watchlist and
    its quick-add prefill, the peer-comparison technical columns, the bulk/block
    deal price context (where the floor was reporting thin NSE names as "not
    NSE-listed" — false), and the institutional-footprint lookup.
    """
    # Try enhanced volume fetcher first
    try:
        volume_fetcher = vf.VolumeFetcher(verbose=False)
        if not enforce_liquidity:
            volume_fetcher.MIN_TURNOVER = 0   # instance attr shadows the class floor
        df = volume_fetcher.fetch_with_volume(symbol, days=days, validate=True)
        if df is not None:
            return _drop_unusable_bars(df)
    except Exception as e:
        _log.warning("VolumeFetcher error for %s: %s", symbol, e)

    # Fallback to screener_pipeline
    return _drop_unusable_bars(
        sp.fetch_ohlcv(symbol, days=days,
                       min_turnover=None if enforce_liquidity else 0))


@st.cache_data(ttl=300, show_spinner=False)
def cached_fetch_nifty50(days: int = 300):
    # Same forming-bar hazard as the per-symbol fetch: a NaN last close on the
    # index turns every relative-strength reading into nan.
    return _drop_unusable_bars(sp.fetch_nifty50(days=days))


def compute_portfolio_summary() -> dict:
    """Live P&L + BOTH risk numbers over all open positions. Cheap to call
    repeatedly — cached_fetch_ohlcv handles the network-call caching underneath.

    The arithmetic lives in `portfolio_risk`, not here (B-106). It used to be
    inline and it computed risk from `entry_price - stop_loss`: INITIAL risk,
    frozen at entry, on a page showing live prices. Being inside this file also
    meant it could not be tested, because importing this module runs the app.
    """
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
            # Fires when the RSI 60-40 with-trend setup is live; the compared
            # value is the setup's standalone quality (score_base 0-100), else 0.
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


@st.cache_data(ttl=1800, show_spinner=False)
def cached_fetch_bhavcopy_universe(top_n: int) -> list[str]:
    return sp.fetch_bhavcopy_top_volume(top_n)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_fetch_fundamentals(symbol: str) -> dict:
    return council.fetch_fundamentals(symbol)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_fundamentals_deep(symbol: str) -> dict:
    """FR-1 statement layer. Four yfinance statement calls, so cache it hard —
    annual/quarterly filings change quarterly at best, never intraday."""
    return fdeep.derive_fundamentals(symbol)


def resolve_screener_sessionid() -> str | None:
    """Screener.in sessionid, in priority order: (1) auto-grabbed from a local
    browser cookie, (2) the value manually saved in the DB (Plan B — for when
    the browser auto-grab finds nothing). None if neither is available."""
    try:
        sid, _browser = bch.get_screener_sessionid()
        if sid:
            return sid
    except Exception:
        pass
    try:
        import portfolio_db as _db
        return _db.get_setting("screener_sessionid") or None
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_red_flags(symbol: str, sessionid: str | None) -> dict:
    """Cached core, keyed on (symbol, sessionid) so saving a sessionid (Plan B)
    invalidates the entry and the screener-gated checks re-run."""
    _own = cached_nse_ownership(symbol)
    _pledge = ((_own["pledge_pct"], _own["pledge_as_of"])
               if _own.get("pledge_pct") is not None else None)
    return rflags.evaluate(symbol, cached_fetch_fundamentals(symbol),
                           cached_fundamentals_deep(symbol), sessionid,
                           promoter_series=_own["series"],
                           promoter_pledge=_pledge,
                           auditor_scan=cached_nse_auditor_scan(symbol))


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def cached_nse_auditor_scan(symbol: str):
    """Plan A (auditor) — scan free NSE announcements for an auditor-resignation
    or adverse/qualified-opinion filing. Returns (state, detail, as_of) or None
    on import/lookup failure (→ the check stays NOT_CHECKED, no source)."""
    try:
        import nse_announcements as _na
        return _na.scan_auditor(symbol)
    except Exception:
        return None


def cached_red_flags(symbol: str) -> dict:
    """FR-4 checks. The session lookup is best-effort — with no cookie the
    screener-gated checks come back NOT_CHECKED, the honest answer, and the user
    can paste a sessionid via the 'Unlock screener.in checks' panel."""
    return _cached_red_flags(symbol, resolve_screener_sessionid())


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def cached_nse_ownership(symbol: str) -> dict:
    """Free/official promoter data for the FR-4 checks (Plan A — no screener.in
    cookie): promoter-holding history [(period, pct)] oldest→newest PLUS the
    latest promoter-pledge %. Disk cache first (ownership_cache), then a single
    bounded live NSE fetch if the cache is thin or lacks pledge."""
    import datetime as _dt
    out = {"series": [], "pledge_pct": None, "pledge_as_of": None}
    try:
        import ownership_cache as _oc
        import nse_shareholding_fetch as _nsf
    except Exception:
        return out

    def _key(period):
        d = _nsf._period_date(period)
        return d or _dt.datetime.min

    q = (_oc.load(symbol).get("quarters") or {})
    disk = sorted(((p, v) for p, v in q.items()), key=lambda t: _key(t[0]))
    series = [(p, float(v["promoter"])) for p, v in disk
              if isinstance(v.get("promoter"), (int, float))]
    pledge_pct, pledge_as_of = None, None
    if disk:
        _latest_p, _latest_v = disk[-1]
        if isinstance(_latest_v.get("promoter_pledge_pct"), (int, float)):
            pledge_pct, pledge_as_of = float(_latest_v["promoter_pledge_pct"]), _latest_p
    if len(series) >= 2 and pledge_pct is not None:
        return {"series": series, "pledge_pct": pledge_pct, "pledge_as_of": pledge_as_of}

    try:                                    # single bounded live fetch (cached here)
        res = _nsf.fetch_ownership(symbol, quarters=5)
        if res:
            qs = sorted(res.get("quarters", []), key=lambda d: _key(d.get("period")))
            live = [(d.get("period"), float(d["promoter"])) for d in qs
                    if isinstance(d.get("promoter"), (int, float))]
            if len(live) >= 2:
                series = live
            latest = res.get("latest") or (qs[-1] if qs else None)
            if latest and isinstance(latest.get("promoter_pledge_pct"), (int, float)):
                pledge_pct, pledge_as_of = float(latest["promoter_pledge_pct"]), latest.get("period")
    except Exception:
        pass
    return {"series": series, "pledge_pct": pledge_pct, "pledge_as_of": pledge_as_of}

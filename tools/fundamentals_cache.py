"""Fundamentals, red-flag and universe caches — extracted from dashboard_app.py (B-87r).

`desk_pages/delete_funnel.py` needs `cached_fundamentals_deep`, `cached_red_flags`
and `cached_fetch_bhavcopy_universe`, but a page must never import the monolith:
under Streamlit `dashboard_app` is `__main__`, so importing it re-runs the whole
app inside the page's render() and crashes on duplicate widget keys.

This module owns the helpers so both `dashboard_app.py` (which re-imports every
name, so its call sites are unchanged) and desk pages can share one cache.
Moved verbatim.
"""
from __future__ import annotations

import streamlit as st

import browser_cookie_helper as bch
import fundamentals_deep as fdeep
import red_flags as rflags
import screener_pipeline as sp
import stock_council as council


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

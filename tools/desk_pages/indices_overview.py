"""Indices overview desk page — per-index multi-period returns vs Nifty 500.

Pure computation lives in `index_returns` (stdlib-only, testable offline).
This page owns I/O (yfinance history) and rendering. SwingEdge default view:
3M table, sortable by name / 3M return / excess vs benchmark / drawdown /
20D vol.

Context, not a signal — no BUY/SELL, no master /100. Missing input renders
missing, never zero.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

import index_returns as ir


#: Indices to cover: broad + the eleven NSE sector indices whose closes NSE
#: publishes in the all-indices file (sector_rotation.NSE_INDEX_NAMES).
#: Nifty 500 (^CRSLDX) is the excess-return benchmark, matching SwingEdge.
UNIVERSE: list[dict] = [
    {"symbol": "^NSEI", "name": "Nifty 50", "category": "Broad", "status": "Ready"},
    {"symbol": "^CRSLDX", "name": "Nifty 500", "category": "Broad", "status": "Ready"},
    {"symbol": "^NSEBANK", "name": "Nifty Bank", "category": "Sector", "status": "Ready"},
    {"symbol": "NIFTY_FIN_SERVICE.NS", "name": "Nifty Financial Services",
     "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXIT", "name": "Nifty IT", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXPHARMA", "name": "Nifty Pharma", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXAUTO", "name": "Nifty Auto", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXFMCG", "name": "Nifty FMCG", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXMETAL", "name": "Nifty Metal", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXREALTY", "name": "Nifty Realty", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXENERGY", "name": "Nifty Energy", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXINFRA", "name": "Nifty Infrastructure", "category": "Sector", "status": "Ready"},
    {"symbol": "^CNXCONSUM", "name": "Nifty India Consumption", "category": "Sector", "status": "Ready"},
]


def _yf_frame(ticker: str, period: str = "3mo") -> pd.DataFrame | None:
    """Download index history and return an NSE-format frame.

    Columns: "Index Date" + "Closing Index Value", oldest first. None on any
    failure — a missing index is reported as missing data, never guessed.
    """
    import yfinance as yf
    try:
        df = yf.download(ticker, period=period, interval="1d",
                         progress=False, auto_adjust=True)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    if "Close" not in df.columns:
        return None
    close = pd.to_numeric(df["Close"], errors="coerce").dropna()
    if len(close) < 2:
        return None
    return pd.DataFrame({
        "Index Date": close.index,
        "Closing Index Value": close.values,
    })


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def _load():
    """Fetch history for every index, compute returns, return (results, as_of).

    Network-bound; cached so a rerun within the TTL does not re-fetch.
    """
    frames: dict[str, pd.DataFrame] = {}
    for entry in UNIVERSE:
        frame = _yf_frame(entry["symbol"])
        if frame is not None:
            frames[entry["name"]] = frame
    results = ir.compute_index_returns(UNIVERSE, frames)
    return results, date.today().isoformat()


def _sort_key(sort_by: str):
    """Key function for sorting results; None values always sort last."""

    def key(r: dict):
        v = r[sort_by]
        if sort_by == "name":
            if v is None:
                return (2, "")          # missing name sorts last
            return (0, v)               # real names ascending
        if v is None:
            return (2, 0)               # missing values always last
        return (1, -v)                  # descending: negate so higher sorts first
    return key


def render() -> None:
    st.subheader("Indices Overview — returns vs Nifty 500 benchmark")
    st.caption(
        "3M return, excess vs Nifty 500, trend, drawdown and 20-session "
        "volatility for each index. Context, not a signal — no BUY/SELL, "
        "no master /100. Missing input renders missing, never zero."
    )

    results, as_of = _load()
    if not results:
        st.warning("No index data available right now.")
        return

    # ── Sort control (SwingEdge default: 3M excess) ───────────────────
    sort_by = st.selectbox(
        "Sort by",
        ["Name", "3M Return", "Excess vs Nifty 500", "Drawdown", "20D Vol"],
        index=1,
        key="idx_sort_by",
    )
    key_map = {
        "Name": "name",
        "3M Return": "ret_3m",
        "Excess vs Nifty 500": "excess_3m",
        "Drawdown": "drawdown_pct",
        "20D Vol": "vol_20d",
    }
    ordered = sorted(results, key=_sort_key(key_map[sort_by]))

    # ── Table rows ────────────────────────────────────────────────────
    rows = []
    for r in ordered:
        cov = r.get("coverage") or {}
        rows.append({
            "Index": r["name"],
            "Cat": r.get("category") or "",
            "Status": r.get("status") or "",
            "3M %": r["ret_3m"],
            "Excess %": r["excess_3m"],
            "Trend": r["trend"] or "—",
            "DD %": r["drawdown_pct"],
            "20D Vol %": r["vol_20d"],
            "Coverage": (f"{cov.get('have', 0)}/{cov.get('total', 0)}"
                         if cov.get("total") else "—"),
        })

    df = pd.DataFrame(rows)
    st.dataframe(
        df,
        hide_index=True, use_container_width=True,
        column_config={
            "3M %": st.column_config.NumberColumn("3M %", format="%+.2f%%"),
            "Excess %": st.column_config.NumberColumn("Excess %", format="%+.2f%%"),
            "DD %": st.column_config.NumberColumn("DD %", format="%+.2f%%"),
            "20D Vol %": st.column_config.NumberColumn("20D Vol %", format="%.2f%%"),
        },
    )
    st.caption(
        f"Data as of {as_of}. Returns computed over the available span "
        f"(3M requested); excess = index return minus Nifty 500 return in "
        f"percentage points. Coverage = resolved return fields / 5."
    )

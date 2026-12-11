"""Watchlist History page: what was watched and when, and which screeners
found each stock on which day.

Reads `watchlist_history` (kept by database triggers, see portfolio_db) and the
stored screener runs. The shaping is in pure functions; `render()` lays it out.
"""
from __future__ import annotations

import pandas as pd

import portfolio_db as db

HIT, MISS, NO_RUN = "●", "·", ""


def _warnings() -> set[str]:
    """Screeners whose hit is bad news for the stock."""
    import opportunity_hub as oh
    return set(oh.RISK_SCANNERS) | {"Inverted Flag & Pole"}


def stays_frame(history: pd.DataFrame, today: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per stay on a list."""
    cols = ["Stock", "Status", "Added", "Removed", "Days", "Added from", "List"]
    if history.empty:
        return pd.DataFrame(columns=cols)
    today = (today or pd.Timestamp.now()).normalize()
    added = pd.to_datetime(history["added_at"], format="ISO8601").dt.normalize()
    gone = pd.to_datetime(history["removed_at"], format="ISO8601").dt.normalize()
    return pd.DataFrame({
        "Stock": history["symbol"],
        "Status": ["Watching" if pd.isna(g) else "Removed" for g in gone],
        "Added": added.dt.strftime("%Y-%m-%d"),
        "Removed": gone.dt.strftime("%Y-%m-%d").fillna(""),
        "Days": (gone.fillna(today) - added).dt.days,
        "Added from": history["source"].fillna("").str.strip(" —"),
        "List": history["list_name"],
    })[cols]


def summary_frame(hits: pd.DataFrame, runs: pd.DataFrame, warnings: set[str]) -> pd.DataFrame:
    """One row per screener that ever listed the stock, newest appearance first.

    `In a row` counts back over that screener's own stored runs, so a day it did
    not run neither breaks nor extends the streak.
    """
    cols = ["Screener", "Type", "Days listed", "First", "Last", "In a row now"]
    if hits.empty:
        return pd.DataFrame(columns=cols)
    ran = runs.groupby("screener")["run_date"].agg(lambda s: sorted(set(s), reverse=True))
    out = []
    for name, g in hits.groupby("screener"):
        days = set(g["run_date"])
        streak = 0
        for d in ran.get(name, []):
            if d not in days:
                break
            streak += 1
        out.append((name, "Warning" if name in warnings else "Setup",
                    len(days), min(days), max(days), streak))
    return (pd.DataFrame(out, columns=cols)
            .sort_values(["Last", "Days listed"], ascending=False, ignore_index=True))


def grid_frame(hits: pd.DataFrame, runs: pd.DataFrame, order: list[str], n: int) -> pd.DataFrame:
    """Screeners down, the last `n` run dates across (newest first)."""
    dates = sorted(set(runs["run_date"]), reverse=True)[:n]
    hit = set(zip(hits["screener"], hits["run_date"]))
    ran = set(zip(runs["screener"], runs["run_date"]))
    g = pd.DataFrame(
        [[HIT if (s, d) in hit else MISS if (s, d) in ran else NO_RUN for d in dates]
         for s in order], index=pd.Index(order, name="Screener"), columns=dates)
    return g[(g == HIT).any(axis=1)]


def render() -> None:
    import streamlit as st

    import ui_tables as uit

    st.subheader("Watchlist History")
    history = db.get_watchlist_history()
    runs = db.get_screener_runs()
    stays = stays_frame(history)

    st.markdown("#### Which screeners found this stock")
    watched = list(dict.fromkeys(stays["Stock"]))
    seen = set(watched)
    names = watched + [s for s in db.get_screened_symbols() if s not in seen]
    if not names:
        st.info("Nothing saved yet. Add a stock to your watchlist or run a screener first.")
        return
    c = st.columns([2, 2])
    sym = c[0].selectbox("Stock", names, key="wlh_symbol",
                         help="Stocks you have watched come first, then every stock a screener has found.")
    n = c[1].select_slider("Days shown", options=[10, 20, 30, 60, 90], value=20, key="wlh_days")
    hits = db.get_screener_hits(sym)
    if hits.empty:
        st.info(f"No saved screener run has listed {sym}.")
    else:
        warn = _warnings()
        summ = summary_frame(hits, runs, warn)
        last_run = max(runs["run_date"])
        today = hits.loc[hits["run_date"] == last_run, "screener"]
        m = st.columns(4)
        m[0].metric("Days on any screener", hits["run_date"].nunique())
        m[1].metric("Screeners that found it", len(summ))
        m[2].metric(f"Setups on {last_run}", int((~today.isin(warn)).sum()))
        m[3].metric(f"Warnings on {last_run}", int(today.isin(warn).sum()))
        st.dataframe(summ, hide_index=True, width="stretch")
        grid = grid_frame(hits, runs, list(summ["Screener"]), n)
        st.markdown(f"**Day by day, last {n} run dates**")
        if grid.empty:
            st.caption(f"{sym} was not on any screener in this window.")
        else:
            grid.columns = [pd.Timestamp(d).strftime("%d %b") for d in grid.columns]
            st.dataframe(grid, width="stretch")
        st.caption(f"**{HIT}** listed | **{MISS}** the screener ran and did not list it | blank: no saved "
                   "result that day, so it either did not run or found nothing. "
                   f"Saved runs start {min(runs['run_date'])}. Being listed is a record, not a "
                   f"buy signal. [Open {sym} in Stock Analyzer]({uit.analyze_url(sym)})")

    st.markdown("#### Every stock you have watched")
    if stays.empty:
        st.info("Nothing on a watchlist yet.")
        return
    show = st.segmented_control("Show", ["All", "Watching", "Removed"], default="All",
                                key="wlh_show", label_visibility="collapsed") or "All"
    st.dataframe(stays if show == "All" else stays[stays["Status"] == show],
                 hide_index=True, width="stretch")
    st.caption("Recorded from 11 Dec 2026. Stocks removed before then are not here: "
               "the desk did not keep them.")

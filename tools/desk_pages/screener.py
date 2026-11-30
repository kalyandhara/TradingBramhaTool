"""Screener page — extracted from dashboard_app.py (B-87r).

Runs the daily screener pipeline manually and renders the scored shortlist
with Chart and Analyze click-through columns.
"""

from datetime import date

import pandas as pd
import streamlit as st

import out_paths as _out
import portfolio_db as db
import screener_pipeline as sp
import ui_tables as uit


def render() -> None:
    st.subheader("Daily Screener Pipeline")
    st.caption(
        "Normally runs automatically at 4:05 PM via Task Scheduler. "
        "Use this to trigger it manually (~3-4 min for ~200-250 stocks)."
    )

    today_path = (_out.resolve(f"screener_{date.today():%Y%m%d}.xlsx")
                  or _out.out_path(f"screener_{date.today():%Y%m%d}.xlsx"))

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Run Screener Pipeline Now", type="primary"):
            with st.spinner("Fetching Bhavcopy + Chartink, scoring stocks..."):
                results = sp.run_pipeline()
            if results is None or results.empty:
                st.error("Pipeline produced no results — check Pipeline Log tab.")
            else:
                st.session_state["screener_results"] = results
                st.success(f"Scored {len(results)} stocks.")

    with col_b:
        if today_path.exists():
            if st.button("Load Today's Saved Results"):
                st.session_state["screener_results"] = pd.read_excel(
                    today_path, sheet_name="Shortlist"
                )
        else:
            st.caption("No saved results for today yet.")

    results = st.session_state.get("screener_results")
    if results is not None and not results.empty:
        filt = st.text_input("Filter by symbol contains")
        view = results
        if filt:
            view = view[view["Symbol"].str.contains(filt.upper(), na=False)]

        # Prepend a click-through "Chart" column that opens the multi-chart
        # tool at localhost:5001 for each row. Bare NSE symbols get .NS so
        # yfinance resolves (indices with a leading ^ pass through).
        view = view.copy()
        def _chart_url(s):
            s = str(s).strip().upper()
            if not s: return None
            return f"http://localhost:5001/?symbol={s if ('.' in s or s.startswith('^')) else s + '.NS'}&tf=1d"
        view.insert(1, "Chart", view["Symbol"].map(_chart_url))
        view = uit.with_analyze_col(view, "Symbol", after="Chart")

        uit.paginated_df(
            view, key="screener_main",
            column_config={
                "Chart": st.column_config.LinkColumn(
                    "Chart", help="Open in Chart Tool", display_text="Open ↗", width="small",
                ),
                "Analyze": uit.analyze_colcfg(),
                "Minervini /8": st.column_config.ProgressColumn(min_value=0, max_value=8),
                "TechnoFunda /6": st.column_config.ProgressColumn(min_value=0, max_value=6),
                "Total /14": st.column_config.ProgressColumn(min_value=0, max_value=14),
            },
        )

        if today_path.exists():
            st.download_button(
                "Download Excel", data=today_path.read_bytes(),
                file_name=today_path.name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        pick = st.selectbox("Send a symbol to Stock Analyzer", sorted(results["Symbol"].unique()))
        if st.button("Analyze →"):
            st.session_state["selected_symbol"] = pick
            st.info("Symbol set — switch to the **Stock Analyzer** tab above.")

        with st.expander("Bulk-add to Watchlist"):
            bulk_picks = st.multiselect(
                "Select symbols to add", sorted(results["Symbol"].unique()),
                key="bulk_wl_picks",
            )
            if st.button("Add selected to Watchlist", key="bulk_wl_add"):
                for sym in bulk_picks:
                    db.add_watchlist_symbol(sym, "From Screener")
                st.success(f"Added {len(bulk_picks)} symbol(s) to watchlist.")
    else:
        st.info("No results yet — run the pipeline or load today's saved file.")

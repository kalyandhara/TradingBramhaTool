"""Portfolio page — extracted from dashboard_app.py (B-87r).

Position tracker: add/open positions, drawdown strip, exposure (reports, never
judges), per-row P&L / R-multiple against the opening stop, trade journal with
realised R, and book correlation.

`cached_fetch_ohlcv` and `compute_portfolio_summary` come from `alert_state`,
never from `dashboard_app`: importing the monolith from a page re-runs the
whole app inside render() and crashes on duplicate widget keys. The summary is
recomputed on every render (alert_state's module-level `portfolio_summary` is
frozen at first import, so it would go stale after adding a position). Heavy/optional deps
(equity_curve, sector_column, book_correlation) are imported lazily inside
render() so this page existing never slows or breaks another page.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

import book_correlation as _bc
import help_panels
import position_sizing as psz
import portfolio_db as db
import portfolio_risk as prisk
import report_style as rs
import sector_column as _sc
import ui_tables as uit
from alert_state import cached_fetch_ohlcv, compute_portfolio_summary


def render() -> None:
    portfolio_summary = compute_portfolio_summary()
    st.subheader("Portfolio / Position Tracker")

    # Beginner-friendly help
    help_panels.render("portfolio")
    with st.form("add_position_form", clear_on_submit=True):
        st.caption("Add a position")
        c1, c2, c3 = st.columns(3)
        p_symbol = c1.text_input("Symbol").strip().upper()
        p_entry = c2.number_input("Entry price", min_value=0.0, step=0.5)
        p_qty = c3.number_input("Quantity", min_value=0.0, step=1.0)
        c4, c5, c6 = st.columns(3)
        p_date = c4.date_input("Entry date", value=date.today())
        p_stop = c5.number_input("Stop loss", min_value=0.0, step=0.5)
        p_target = c6.number_input("Target", min_value=0.0, step=0.5)
        p_notes = st.text_input("Notes (setup, thesis, etc.)")
        if st.form_submit_button("Add Position", type="primary"):
            if not p_symbol or p_entry <= 0 or p_qty <= 0:
                st.warning("Symbol, entry price, and quantity are required.")
            else:
                db.add_position(p_symbol, p_entry, p_qty, p_date.isoformat(),
                                 stop_loss=p_stop or None, target=p_target or None,
                                 notes=p_notes)
                st.success(f"Added {p_symbol}.")

    import equity_curve as _ec      # B-110: drawdown, recorded or reconstructed
    try:
        _dd_html, _dd_caps = _ec.portfolio_strip(
            db, lambda s: cached_fetch_ohlcv(s, days=1500, enforce_liquidity=False))
    except Exception as _e:         # a card must not take the tracker down with it
        _dd_html, _dd_caps = "", [f"Drawdown unavailable — {type(_e).__name__}: {_e}"]
    st.markdown(_dd_html, unsafe_allow_html=True)
    for _c in _dd_caps:
        st.caption(_c)

    open_pos = db.get_open_positions()
    if open_pos.empty:
        st.info("No open positions.")
    else:
        # ── Exposure (B-107) — the component the reference pipeline names and
        # the desk did not have. It REPORTS and does not judge: every threshold
        # here would be a statement about risk appetite, which is the owner's to
        # make once and deliberately, not a default smuggled in by a card.
        def _last_px(sym: str):
            _d = cached_fetch_ohlcv(sym, enforce_liquidity=False)
            if _d is None or _d.empty:
                return None
            return float(_d["close"].iloc[-1]), 0.0     # prev close unused here

        _exp = prisk.exposure(open_pos, _last_px,
                              portfolio_summary["total_capital"],
                              sectors=_sc.symbol_sectors(
                                  open_pos["symbol"].tolist()))
        _cards, _caps = prisk.exposure_strip(_exp)
        st.markdown(_cards, unsafe_allow_html=True)
        for _c in _caps:
            st.caption(_c)
        # B-173: what sector labels miss — which holdings move as one.
        _bc.render(st, open_pos["symbol"].tolist(),
                   lambda s_: cached_fetch_ohlcv(s_, enforce_liquidity=False),
                   weights={r["symbol"]: float(r["entry_price"]) * float(r["quantity"])
                            for _, r in open_pos.iterrows()}, key="pf_corr")

        rows = []
        for _, pos in open_pos.iterrows():
            df = cached_fetch_ohlcv(pos["symbol"], enforce_liquidity=False)
            current = float(df["close"].iloc[-1]) if df is not None and not df.empty else None
            pl_pct = ((current - pos["entry_price"]) / pos["entry_price"] * 100
                      ) if current else None
            # R against the stop the trade was OPENED with (positions.initial_stop),
            # not today's stop: a raised stop shrinks entry - stop, and R measured
            # against it inflates every winner. Falls back to stop_loss for a row
            # whose initial stop is unknown.
            _r_stop = pos.get("initial_stop")
            if _r_stop is None or pd.isna(_r_stop):
                _r_stop = pos["stop_loss"]
            r_mult = psz.r_multiple(pos["entry_price"], _r_stop, current)
            rows.append({
                "id": pos["id"], "Symbol": pos["symbol"], "Entry": pos["entry_price"],
                "Qty": pos["quantity"], "Current": current,
                "P&L %": rs.gain_loss_badge(pl_pct) if pl_pct is not None else "—",
                "R-Multiple": f"{r_mult:.2f}R" if r_mult is not None else "—",
                "Stop": pos["stop_loss"], "Initial stop": pos.get("initial_stop"),
                "Target": pos["target"],
                "Entry Date": pos["entry_date"], "Notes": pos["notes"],
            })
        uit.paginated_df(pd.DataFrame(rows).drop(columns=["id"]), key="portfolio_open")

        st.caption("Close a position")
        close_id = st.selectbox(
            "Position", open_pos["id"],
            format_func=lambda i: f"#{i} — {open_pos.loc[open_pos['id'] == i, 'symbol'].iloc[0]}",
        )
        cc1, cc2, cc3 = st.columns(3)
        close_price = cc1.number_input("Closed price", min_value=0.0, step=0.5)
        close_date_in = cc2.date_input("Closed date", value=date.today())
        if cc3.button("Close Position"):
            if close_price <= 0:
                st.warning("Enter the closed price.")
            else:
                db.close_position(close_id, close_price, close_date_in.isoformat())
                st.success(f"Closed position #{close_id}.")

        with st.expander("Trade journal (closed positions)"):
            closed_pos = db.get_closed_positions()
            if closed_pos.empty:
                st.caption("No closed positions yet.")
            else:
                closed_pos = closed_pos.copy()
                closed_pos["P&L %"] = (
                    (closed_pos["closed_price"] - closed_pos["entry_price"])
                    / closed_pos["entry_price"] * 100
                ).apply(rs.gain_loss_badge)
                closed_pos["Result"] = closed_pos["closed_price"].ge(closed_pos["entry_price"]).map(
                    {True: "Win", False: "Loss"}
                )
                # Realised R against the opening stop. Blank, not 0, when the trade had
                # no stop: an unbounded risk has no R, and 0R would read as a scratch.
                _r = [psz.r_multiple(e, s0, x) for e, s0, x in zip(
                    closed_pos["entry_price"],
                    closed_pos.get("initial_stop", closed_pos["stop_loss"]),
                    closed_pos["closed_price"])]
                closed_pos["R"] = [f"{v:+.2f}R" if v is not None else "—" for v in _r]
                _rs = [v for v in _r if v is not None]
                if _rs:
                    st.caption(f"Realised R over {len(_rs)} closed trade(s) with a stop: "
                               f"mean **{sum(_rs) / len(_rs):+.2f}R**, "
                               f"total **{sum(_rs):+.2f}R**. 1R = entry − the stop the "
                               f"trade was opened with.")
                uit.paginated_df(
                    closed_pos[["symbol", "entry_price", "closed_price", "quantity",
                                "P&L %", "R", "Result", "entry_date", "closed_date", "notes"]],
                    key="portfolio_closed",
                )

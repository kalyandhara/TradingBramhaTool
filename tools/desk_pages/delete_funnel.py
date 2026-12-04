"""Delete Funnel page — extracted from dashboard_app.py (B-87r).

The technofunda 8-filter subtractive sieve (B-38): each filter can only DELETE;
survivors are a shortlist, not a buy list. The chart legs (F6-F8) are backtested
separately (funnel_backtest.py); the fundamental legs are gathered live.

The shared caches come from `alert_state` (`cached_fetch_ohlcv`,
`cached_fetch_nifty50`) and `fundamentals_cache` (`cached_fundamentals_deep`,
`cached_red_flags`, `cached_fetch_bhavcopy_universe`), never from
`dashboard_app`: importing the monolith from a page re-runs the whole app inside
render() and crashes on duplicate widget keys. The
page-private helpers (`_FUNNEL_TONE`, `_funnel_bench_12m`, `_funnel_context`,
`_render_funnel_survivor`) move verbatim with the body.
"""
from __future__ import annotations

from evidence_chip import evidence_chip

import pandas as pd
import streamlit as st

import funnel_backtest as fbt
import portfolio_db as db
import report_style as rs
import technofunda_funnel as tff
from alert_state import cached_fetch_nifty50, cached_fetch_ohlcv
from fundamentals_cache import (
    cached_fetch_bhavcopy_universe,
    cached_fundamentals_deep,
    cached_red_flags,
)


_FUNNEL_TONE = {tff.PASS: "good", tff.CAVEAT: "warn", tff.DELETE: "risk"}


@st.cache_data(ttl=900, show_spinner=False)
def _funnel_bench_12m() -> float | None:
    """Nifty trailing ~12-month return (fraction) for the F7 relative-strength
    leg. Cached so a whole funnel run shares one benchmark read."""
    try:
        c = cached_fetch_nifty50(days=520)["close"].dropna()
        n = tff.Thresholds().rs_lookback
        if len(c) > n:
            return float(c.iloc[-1] / c.iloc[-1 - n] - 1.0)
    except Exception:
        pass
    return None


def _funnel_context(symbol: str, bench_ret_12m: float | None) -> dict:
    """Assemble one symbol's funnel context from the existing cached fetchers.
    Fundamentals + red-flags are the slow legs; both are already st.cache_data."""
    try:
        # The DEEP statement payload (CAGRs, ROCE, FCF, D/E, interest coverage) —
        # NOT cached_fetch_fundamentals, which is the yfinance .info snapshot.
        deep = cached_fundamentals_deep(symbol)
    except Exception:
        deep = None
    try:
        flags = cached_red_flags(symbol)
    except Exception:
        flags = None
    try:
        price = cached_fetch_ohlcv(symbol, days=520)   # ≥252 bars for RS + 200DMA
    except Exception:
        price = None
    return tff.build_context(symbol, deep=deep, flags=flags, price=price,
                             bench_ret_12m=bench_ret_12m)


def _render_funnel_survivor(result) -> None:
    """One survivor card: the eight filter chips (pass/caveat) + action buttons.
    Survivors carry no DELETE outcome by definition, so every chip is green or
    amber; the reason strings (which carry the numbers) sit in a 'why' expander."""
    sym = result.symbol
    chips = "".join(
        rs.chip(o.fid, _FUNNEL_TONE.get(o.verdict, "neutral")) for o in result.outcomes)
    cav = (f'<div style="margin-top:4px;font-size:11px;color:{rs.TOKENS["accent"]};">'
           f'⚠ {len(result.caveats)} caveat(s) — unverified, not confirmed clean</div>'
           if result.caveats else "")
    st.markdown(
        rs.card(f'<div style="display:flex;align-items:baseline;gap:8px;">'
                f'<span style="font-weight:700;font-size:15px;color:{rs.TOKENS["text"]};">'
                f'{sym}</span>'
                f'<span style="font-size:11px;color:{rs.TOKENS["good"]};">survives all 8</span>'
                f'</div><div style="margin-top:6px;">{chips}</div>{cav}',
                emphasis=False),
        unsafe_allow_html=True)
    with st.expander("why it survived"):
        for o in result.outcomes:
            st.markdown(f"- **{o.fid} {o.label}** — {o.reason}")
    b1, b2, b3 = st.columns(3)
    with b1:
        if st.button("♥ Watchlist", key=f"df_wl_{sym}", width="stretch"):
            db.add_watchlist_symbol(sym, "Delete Funnel survivor")
            st.toast(f"♥ {sym} → Watchlist")
    with b2:
        if st.button("↗ Analyze", key=f"df_an_{sym}", width="stretch"):
            st.session_state["current_page"] = "Stock Analyzer"
            st.session_state["sa_symbol_override"] = sym
            st.rerun()
    with b3:
        if st.button("⊕ Roster", key=f"df_ro_{sym}", width="stretch"):
            roster = st.session_state.setdefault("sa_roster", [])
            if sym not in roster:
                roster.append(sym)
            st.toast(f"⊕ {sym} → Roster ({len(roster)})")


def render() -> None:
    st.subheader("Delete Funnel")
    st.caption("The technofunda 8-filter **delete** sieve — each filter can only "
               "*remove* a name; what survives is a shortlist to research. "
               "Fundamentals first (growth · cash · leverage · returns · governance), "
               "then price (>200 DMA · relative strength · accumulation). "
               "The chart legs are backtested in `funnel_backtest.py`; passing means "
               "*investable and confirmed*. "
               + evidence_chip("unmeasured", "Funnel as a whole"))

    _fc1, _fc2 = st.columns([2, 1])
    with _fc1:
        _src = st.radio("Universe to sieve", ["Watchlist", "Paste symbols",
                        "Top-volume universe"], horizontal=True, key="df_src")
    with _fc2:
        _strict = st.checkbox("Strict", value=True, key="df_strict",
                              help="A filter that can't be evaluated DELETES the name "
                                   "(burden of proof). Off = it passes with a caveat.")

    _syms: list[str] = []
    if _src == "Watchlist":
        try:
            _wl = db.get_watchlist()
            _syms = [str(s).upper() for s in _wl["symbol"].tolist()] if not _wl.empty else []
        except Exception:
            _syms = []
        if not _syms:
            st.info("Your Watchlist is empty — add names on the Watchlist page, or "
                    "pick another universe.")
    elif _src == "Paste symbols":
        _txt = st.text_area("Symbols (comma / space / newline separated)",
                            key="df_paste", height=90, placeholder="TITAN, CDSL, KPITTECH")
        _norm = (_txt or "").replace(",", " ").replace("\n", " ").replace("\t", " ")
        _syms = [t.strip().upper() for t in _norm.split() if t.strip()]
    else:
        _n = st.number_input("Top-volume names", min_value=5, max_value=60, value=25,
                             step=5, key="df_topn")
        if st.checkbox("Load universe", key="df_load_univ"):
            try:
                _syms = cached_fetch_bhavcopy_universe(int(_n))
            except Exception as _e:
                st.error(f"Could not load the top-volume universe: {_e}")

    # The two fundamental legs fan out to yfinance statements + NSE ownership per
    # name, so a big list is slow. Cap hard and say so, rather than hang.
    _CAP = 50
    if len(_syms) > _CAP:
        st.warning(f"{len(_syms)} names — sieving the first {_CAP} "
                   f"(fundamentals + red-flags are fetched per name).")
        _syms = _syms[:_CAP]

    with st.expander("Thresholds (defaults match the strategy page)"):
        _t = tff.Thresholds()
        _cta, _ctb, _ctc = st.columns(3)
        with _cta:
            _t.min_rev_cagr_3y = st.number_input("Min rev CAGR 3Y %", value=float(_t.min_rev_cagr_3y), key="df_t_rev")
            _t.min_profit_cagr_3y = st.number_input("Min profit CAGR 3Y %", value=float(_t.min_profit_cagr_3y), key="df_t_pro")
        with _ctb:
            _t.max_de = st.number_input("Max D/E", value=float(_t.max_de), step=0.1, key="df_t_de")
            _t.min_interest_cov = st.number_input("Min interest cover ×", value=float(_t.min_interest_cov), step=0.5, key="df_t_cov")
        with _ctc:
            _t.min_roce = st.number_input("Min ROCE %", value=float(_t.min_roce), key="df_t_roce")
            _t.max_base_range = st.number_input("Max base range (F8)", value=float(_t.max_base_range), step=0.01, key="df_t_base")

    if st.button("Run the funnel", type="primary", disabled=not _syms, key="df_run"):
        _bench = _funnel_bench_12m()
        if _bench is None:
            st.warning("Nifty benchmark unavailable — the relative-strength leg (F7) "
                       "will delete every name under strict. Consider unchecking Strict.")
        _prog = st.progress(0.0, text="Sieving…")
        _ctxs = []
        for _i, _s in enumerate(_syms):
            _prog.progress((_i + 1) / len(_syms), text=f"{_s}  ({_i + 1}/{len(_syms)})")
            _ctxs.append(_funnel_context(_s, _bench))
        _prog.empty()
        _fr = tff.run_funnel(_ctxs, thresholds=_t, strict=_strict)
        st.session_state["df_result"] = _fr
        st.session_state["df_result_bench"] = _bench

    _fr = st.session_state.get("df_result")
    if _fr is not None:
        st.markdown(rs.section("Funnel drop-off"), unsafe_allow_html=True)
        st.caption(f"**{_fr.n_in}** in → **{_fr.n_out}** survive. Each row is where "
                   f"the universe died — a name is deleted by the *first* filter it fails.")
        _remaining = _fr.n_in
        _rows = []
        for _fid, _label, _killed in _fr.dropoff:
            _remaining -= _killed
            _rows.append({"Filter": f"{_fid} {_label}", "Deleted here": _killed,
                          "Left": _remaining})
        st.dataframe(pd.DataFrame(_rows), hide_index=True, width="stretch")

        if _fr.survivors:
            st.markdown(rs.section(f"Survivors ({len(_fr.survivors)})"),
                        unsafe_allow_html=True)
            _surv = [_fr.results[s] for s in _fr.survivors]
            for _i in range(0, len(_surv), 3):
                _cols = st.columns(3)
                for _col, _r in zip(_cols, _surv[_i:_i + 3]):
                    with _col:
                        _render_funnel_survivor(_r)
        else:
            st.info("Nothing survived all eight filters. In a subtractive sieve that "
                    "is a real answer — widen the universe, relax a threshold, or "
                    "uncheck Strict if too much was deleted for missing data.")

        _deleted = [(s, r) for s, r in _fr.results.items() if not r.survived]
        if _deleted:
            with st.expander(f"Deleted names ({len(_deleted)}) — the reject ledger"):
                _drows = []
                for _s, _r in _deleted:
                    _kill = next((o for o in _r.outcomes if o.verdict == tff.DELETE), None)
                    _drows.append({"Symbol": _s, "Deleted at": _r.deleted_at,
                                   "Reason": _kill.reason if _kill else "—"})
                st.dataframe(pd.DataFrame(_drows), hide_index=True,
                             width="stretch")

    # ── Backtest the price legs — the part of the claim that IS testable ───────
    with st.expander("Backtest the price legs (F6 ∧ F7 ∧ F8)"):
        st.caption("Does requiring all three chart footprints beat a random bar in "
                   "the same tape — and beat any single leg? Point-in-time replay "
                   "over the universe above. **The fundamental legs F1–F5 are not "
                   "point-in-time testable** (yfinance serves only current "
                   "statements), so this measures the chart half only.")
        if not _syms:
            st.info("Pick a universe above first.")
        elif st.button("Run price-legs backtest", key="df_bt_run"):
            with st.spinner(f"Replaying F6∧F7∧F8 over {len(_syms)} names…"):
                try:
                    _bench_df = cached_fetch_nifty50(days=1500)
                    _res = fbt.backtest_price_funnel(
                        _syms, lambda s: cached_fetch_ohlcv(s, days=1500), _bench_df)
                    st.session_state["df_bt_result"] = fbt.format_funnel_backtest(_res)
                except Exception as _e:
                    st.session_state["df_bt_result"] = f"Backtest failed: {_e}"
        if st.session_state.get("df_bt_result"):
            st.code(st.session_state["df_bt_result"], language=None)

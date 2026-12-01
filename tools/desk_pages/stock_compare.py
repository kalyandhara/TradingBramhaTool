"""Stock Comparison page — SwingEdge-style side-by-side (Stock A vs Stock B).

Two symbol slots, a swap button, one shared recorded-metrics table with parallel
A/B columns, a per-stock fundamentals strip, a 52W-range pattern-context row,
and a price-action chart panel. Context, not a signal — no winner, no verdict.

Pure helpers live in `stock_compare_data` (local rec_audit.db bars) and
`stock_compare_metrics`; this page owns I/O for fundamentals (yfinance per
symbol, cached) and rendering via `report_style.py` primitives.
"""
from __future__ import annotations

from html import escape as _escape

import pandas as pd
import streamlit as st

import stock_compare_data as scd
import stock_compare_metrics as scm

# Symbol directory for auto-resolve on the Stock A / Stock B boxes
import symbol_directory as symdir

# report_style primitives (tb-card fence, tb-micro labels, etc.)
import report_style as rs

QUICK_COMPARE = [
    ("RELIANCE vs TCS", "RELIANCE.NS", "TCS.NS"),
    ("HDFC vs ICICI BANK", "HDFCBANK.NS", "ICICIBANK.NS"),
    ("INFY vs WIPRO", "INFY.NS", "WIPRO.NS"),
    ("BHARTIARTL vs JIOFIN", "BHARTIARTL.NS", "JIOFIN.NS"),
]


@st.cache_data(ttl=60 * 60, show_spinner=False)
def _fundamentals(symbol: str) -> dict:
    """yfinance fundamentals for one symbol — cached an hour, {} on failure."""
    try:
        import stock_council as council
    except Exception:
        return {}
    try:
        return council.fetch_fundamentals(symbol) or {}
    except Exception:
        return {}


def _metric_rows(symbol: str, days: int = 400):
    """Return (metrics dict, raw rows) for one symbol, or (None, []) when no bars."""
    rows = scd.fetch_daily_bars(symbol, days=days)
    if not rows:
        return None, []
    return {
        "Sector": None,                      # filled from yfinance below
        "Price": scm.price(rows),
        "10D chg (%)": scm.change_pct(rows, 10),
        "20D chg (%)": scm.change_pct(rows, 20),
        "Dist from 52W H (%)": scm.distance_from_52w_high_pct(rows),
        "RSI (14)": scm.rsi_14(rows),
        "ADX (14)": scm.adx_14(rows),
        "Vol vs avg (×)": scm.volume_vs_avg(rows),
        "Avg daily val (₹ Cr)": scm.avg_daily_value_cr(rows),
    }, rows


def _apply_action(state: dict, action: str, payload=None) -> dict:
    """Pure: given a session-state-like dict and an action, return a new state.

    Actions: "swap" exchanges sc_a/sc_b; "pill" sets both from a (a, b) tuple.
    Never mutates the input — Streamlit owns session_state, this just computes it.
    """
    state = dict(state)
    if action == "swap":
        state["sc_a"], state["sc_b"] = state.get("sc_b", ""), state.get("sc_a", "")
    elif action == "pill" and payload:
        state["sc_a"], state["sc_b"] = payload
    return state


def _fmt(v, fmt="{:.2f}", na="—"):
    if v is None:
        return na
    return fmt.format(v)


def _fund_chips(fund: dict) -> str:
    """HTML chip strip for sector/industry/market cap from the fundamentals dict."""
    chips = []
    if fund.get("sector"):
        chips.append(f'<span style="background:#eef4fb;border-radius:6px;padding:2px 8px;'
                     f'margin-right:6px;font-size:11px;color:#1d4ed8;">{_escape(str(fund["sector"]))}</span>')
    if fund.get("industry"):
        chips.append(f'<span style="background:#f0fdf4;border-radius:6px;padding:2px 8px;'
                     f'margin-right:6px;font-size:11px;color:#166534;">{_escape(str(fund["industry"]))}</span>')
    mcap = fund.get("market_cap")
    if mcap:
        cr = float(mcap) / 1e7
        band = "LARGE" if cr >= 20000 else ("MID" if cr >= 5000 else "SMALL")
        chips.append(f'<span style="background:#fbf2e3;border-radius:6px;padding:2px 8px;'
                     f'margin-right:6px;font-size:11px;color:#92400e;">{band} CAP</span>')
    return "".join(chips)


def render() -> None:
    try:
        _render_body()
    except Exception as _e:
        st.error(f"Stock Comparison page failed to render: {_e}")
        import traceback
        st.code(traceback.format_exc())


def _render_body() -> None:
    st.subheader("Stock Comparison — side by side")
    st.caption(
        "Two NSE stocks, same metrics side by side. Recorded values are from the "
        "desk's own bars (no look-ahead); fundamentals come from yfinance. "
        "Context, not a signal — no winner is picked."
    )

    # ── styled inputs / selectors ─────────────────────────────────
    st.markdown(
        """
        <style>
        /* text inputs: Stock A / Stock B */
        div[data-testid="stTextInput"] input {
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 13px;
            letter-spacing: 0.02em;
            text-transform: uppercase;
        }
        /* combo boxes: Range / Interval */
        div[data-testid="stSelectbox"] > div {
            font-size: 13px;
        }
        /* quick-compare pills */
        div[data-testid="stButton"] > button {
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            border-radius: 6px;
            padding: 4px 10px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # ── Before widgets: apply pending actions (swap / pill / match / resolve) ──
    # Streamlit forbids modifying a session_state key after its widget key has
    # been instantiated in the same run, so all mutations to sc_a/sc_b must
    # happen here, before the text_inputs are created. Button handlers below
    # only set pending flags and rerun.
    if st.session_state.pop("sc_pending_swap", False):
        _a, _b = st.session_state.get("sc_a", ""), st.session_state.get("sc_b", "")
        st.session_state["sc_a"], st.session_state["sc_b"] = _b, _a

    _pending_pill = st.session_state.pop("sc_pending_pill", None)
    if _pending_pill:
        st.session_state["sc_a"], st.session_state["sc_b"] = _pending_pill

    _pending_match = st.session_state.pop("sc_pending_match", None)
    if _pending_match:
        _slot, _sym = _pending_match
        st.session_state[_slot] = _sym

    # Auto-resolve from textbox on_change (same style as ribbon top-right search).
    # The callback stores (raw, resolved, matches); here we apply them before the
    # widgets are instantiated, so the box text updates on the very next run.
    for _slot in ("sc_a", "sc_b"):
        _pending = st.session_state.pop(f"sc_pending_resolve_{_slot}", None)
        if _pending is None:
            continue
        _raw, _resolved, _matches = _pending
        if _resolved != _raw:
            st.session_state[_slot] = _resolved
            st.session_state["sc_show_resolve_caption"] = (_slot, _raw, _resolved)
        if _matches:
            st.session_state["sc_pending_matches"] = (_slot, _matches)

    # ── selector row ──────────────────────────────────────────────
    c1, c2, c3 = st.columns([2, 2, 1])

    def _resolve_raw(raw: str) -> tuple[str, list[dict]]:
        """Resolve raw input to an exact NSE ticker (Home-search style).

        Returns (resolved_symbol, matches). resolved_symbol is the exact ticker
        when there's an unambiguous hit, otherwise the raw input. matches holds
        the candidate list when ambiguous (len > 1), empty otherwise.
        Never modifies session_state.
        """
        sym = raw.strip().upper().replace(".NS", "")
        if not sym:
            return raw, []
        try:
            matches = symdir.search(sym, limit=8)
        except Exception:
            return raw, []
        exact = next((m for m in matches if m.get("symbol", "").upper() == f"{sym}.NS"), None)
        if exact:
            return exact["symbol"], []
        if len(matches) == 1:
            return matches[0]["symbol"], []
        return raw, matches  # ambiguous: let the user pick

    def _on_resolve_a() -> None:
        _raw = st.session_state.get("sc_a", "")
        _resolved, _matches = _resolve_raw(_raw)
        st.session_state["sc_pending_resolve_a"] = (_raw, _resolved, _matches)

    def _on_resolve_b() -> None:
        _raw = st.session_state.get("sc_b", "")
        _resolved, _matches = _resolve_raw(_raw)
        st.session_state["sc_pending_resolve_b"] = (_raw, _resolved, _matches)

    a_raw = c1.text_input("Stock A", key="sc_a", placeholder="e.g. RELIANCE.NS",
                          on_change=_on_resolve_a)
    b_raw = c2.text_input("Stock B", key="sc_b", placeholder="e.g. TCS.NS",
                          on_change=_on_resolve_b)

    # Caption: shown once, right after a successful auto-resolve.
    _show_caption = st.session_state.pop("sc_show_resolve_caption", None)
    if _show_caption:
        _slot, _raw, _resolved = _show_caption
        st.caption(f"Resolved {_raw} → {_resolved}")

    # Ambiguous auto-resolve matches — offer picks like Home's search
    _pending_matches = st.session_state.pop("sc_pending_matches", None)
    if _pending_matches:
        _slot, _matches = _pending_matches
        st.caption(f"No exact NSE ticker for **Stock {_slot[-1].upper()}** — "
                   f"{len(_matches)} match{'es' if len(_matches) != 1 else ''}:")
        _mc = st.columns(min(len(_matches), 4))
        for _mi, _m in enumerate(_matches):
            with _mc[_mi % 4]:
                if st.button(_m.get("display", _m.get("symbol")), key=f"sc_match_{_slot}_{_mi}",
                             width="stretch", help=_m.get("name") or _m.get("symbol")):
                    st.session_state["sc_pending_match"] = (_slot, _m["symbol"])
                    st.rerun()

    if c3.button("Swap A ↔ B", key="sc_swap", use_container_width=True):
        st.session_state["sc_pending_swap"] = True
        st.rerun()

    st.markdown("**Quick compare**")
    pill_cols = st.columns(len(QUICK_COMPARE))
    for i, (label, sa, sb) in enumerate(QUICK_COMPARE):
        if pill_cols[i].button(label, key=f"sc_pill_{i}", use_container_width=True):
            st.session_state["sc_pending_pill"] = (sa, sb)
            st.rerun()

    a_sym = (a_raw or "").strip().upper()
    b_sym = (b_raw or "").strip().upper()

    if not a_sym and not b_sym:
        st.info("Enter two symbols to compare.")
        return

    a_rows = scd.fetch_daily_bars(a_sym) if a_sym else []
    b_rows = scd.fetch_daily_bars(b_sym) if b_sym else []
    a_m, a_bar_rows = _metric_rows(a_sym) if a_sym else (None, [])
    b_m, b_bar_rows = _metric_rows(b_sym) if b_sym else (None, [])

    a_fund = _fundamentals(a_sym) if a_sym else {}
    b_fund = _fundamentals(b_sym) if b_sym else {}

    # ── recorded metrics table (parallel A / B columns) ───────────
    st.markdown(
        rs.card(
            '<div style="display:flex;flex-direction:column;gap:6px;">'
            '<div class="tb-micro" style="margin-top:2px;">Recorded metrics</div>'
            '<div class="tb-micro" style="color:var(--tb-text-muted);font-size:10px;">'
            'Historical measurements from the latest available data — '
            'these do not predict future returns.</div>'
            '</div>',
            title="Recorded metrics",
        ),
        unsafe_allow_html=True,
    )

    metric_defs = [
        ("Sector", lambda m, f: (f.get("sector") if f else None) or (m.get("Sector") if m else None), "{}"),
        ("Price (₹)", lambda m, f: m.get("Price") if m else None, "₹{:,.2f}"),
        "10D chg (%)",
        "20D chg (%)",
        "Dist from 52W H (%)",
        "RSI (14)",
        "ADX (14)",
        "Vol vs avg (×)",
        "Avg daily val (₹ Cr)",
    ]

    hdr = st.columns([2, 2, 2])
    hdr[0].markdown("**Metric**")
    hdr[1].markdown(f"**{_escape(a_sym or 'A')}**")
    hdr[2].markdown(f"**{_escape(b_sym or 'B')}**")
    for mdef in metric_defs:
        if isinstance(mdef, str):
            label, key, fmt = mdef, mdef, "{:.2f}"
        else:
            label, key, fmt = mdef
        row = st.columns([2, 2, 2])
        row[0].markdown(f"**{label}**")
        va = a_m.get(key) if a_m else None
        vb = b_m.get(key) if b_m else None
        row[1].markdown(_fmt(va, fmt))
        row[2].markdown(_fmt(vb, fmt))
    st.markdown(
        '<div class="tb-micro" style="margin-top:4px;">RSI = 14-session Wilder RSI '
        '(neutral 50). ADX = trend strength, not direction. Vol vs avg = last '
        'volume ÷ mean of prior 20. Dist from 52W H needs 252 bars.</div>',
        unsafe_allow_html=True,
    )

    # ── fundamentals strip (per stock) ────────────────────────────
    st.markdown(
        rs.card(
            '<div class="tb-sec" style="margin-top:2px;">Fundamentals</div>'
            '<div style="display:flex;flex-direction:column;gap:6px;">'
            '<div class="tb-micro" style="color:var(--tb-text-muted);font-size:10px;">'
            'Sector / industry / market-cap band, plus P/E · ROE · D/E from yfinance.</div>'
            '</div>',
            title="Fundamentals",
        ),
        unsafe_allow_html=True,
    )
    f1, f2 = st.columns(2)
    with f1:
        _render_stock_card(a_sym, a_bar_rows, a_fund)
    with f2:
        _render_stock_card(b_sym, b_bar_rows, b_fund)

    # ── pattern context: 52W range ────────────────────────────────
    st.markdown(
        rs.card(
            '<div class="tb-sec" style="margin-top:2px;">Pattern context — 52-week range</div>'
            '<div style="display:flex;flex-direction:column;gap:6px;">'
            '<div class="tb-micro" style="color:var(--tb-text-muted);font-size:10px;">'
            '52W low / high / close from the last 252 bars (needs ≥252 bars).</div>'
            '</div>',
            title="Pattern context — 52-week range",
        ),
        unsafe_allow_html=True,
    )
    p1, p2 = st.columns(2)
    with p1:
        _range_card(a_sym, a_bar_rows)
    with p2:
        _range_card(b_sym, b_bar_rows)

    # ── price action panel ────────────────────────────────────────
    st.markdown(
        rs.card(
            '<div class="tb-sec" style="margin-top:2px;">Price action</div>'
            '<div style="display:flex;flex-direction:column;gap:6px;">'
            '<div class="tb-micro" style="color:var(--tb-text-muted);font-size:10px;">'
            'Plotly candles with optional EMA 20/50/200, volume bars, RSI toggle.</div>'
            '</div>',
            title="Price action",
        ),
        unsafe_allow_html=True,
    )
    rng = st.selectbox("Range", ["1M", "3M", "6M", "1Y"], index=2, key="sc_range")
    intv = st.selectbox("Interval", ["D", "W", "M"], index=0, key="sc_intv")
    show_vol = st.checkbox("Volume", value=True, key="sc_vol")
    show_ema = st.checkbox("EMA 20/50/200", value=True, key="sc_ema")
    show_rsi = st.checkbox("RSI (14)", value=False, key="sc_rsi")

    c1p, c2p = st.columns(2)
    with c1p:
        _candle_panel(a_sym, a_bar_rows, rng, intv, show_vol, show_ema, show_rsi, "A")
    with c2p:
        _candle_panel(b_sym, b_bar_rows, rng, intv, show_vol, show_ema, show_rsi, "B")


def _render_stock_card(symbol: str, rows: list, fund: dict) -> None:
    """Header chip strip + a compact fundamentals line for one stock."""
    if not symbol:
        st.markdown("—")
        return
    st.markdown(f"**{symbol}**")
    if fund:
        st.markdown(_fund_chips(fund), unsafe_allow_html=True)
        pe = fund.get("pe"); roe = fund.get("roe"); d2e = fund.get("debt_to_equity")
        st.markdown(
            f'<div class="tb-micro">P/E {_fmt(pe)} · ROE {_fmt(roe, "{:.1f}%")} · '
            f'D/E {_fmt(d2e)} · MKT CAP {_fmt(fund.get("market_cap"), "{:,.0f}")}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.caption("Fundamentals unavailable.")
    if rows:
        lo = float(min(r["low"] for r in rows[-252:])) if len(rows) >= 252 else None
        hi = float(max(r["high"] for r in rows[-252:])) if len(rows) >= 252 else None
        st.markdown(
            f'<div class="tb-micro">Range (last {len(rows)} bars): '
            f'{_fmt(lo, "{:,.0f}")} – {_fmt(hi, "{:,.0f}")}</div>',
            unsafe_allow_html=True,
        )


def _range_card(symbol: str, rows: list) -> None:
    if not symbol:
        st.markdown("—")
        return
    st.markdown(f"**{symbol}**")
    if not rows:
        st.caption("No bars.")
        return
    if len(rows) < 252:
        st.caption(f"{len(rows)} bars — 52W range needs 252.")
        return
    closes = [r["close"] for r in rows]
    lows = [r["low"] for r in rows]
    highs = [r["high"] for r in rows]
    st.markdown(
        f'<div class="tb-micro">52W low {min(lows):,.0f} · 52W high {max(highs):,.0f} · '
        f'Close {closes[-1]:,.0f}</div>', unsafe_allow_html=True,
    )


def _candle_panel(symbol: str, rows: list, rng: str, intv: str,
                  show_vol: bool, show_ema: bool, show_rsi: bool, tag: str) -> None:
    """Plotly candle panel for one stock, or an empty placeholder."""
    import plotly.graph_objects as go

    st.markdown(f"**{symbol}** · {rng} · {intv}")
    if not rows:
        st.caption("No price data.")
        return

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()

    # apply range lookback
    lookback = {"1M": 21, "3M": 63, "6M": 126, "1Y": 252}[rng]
    view = df.tail(lookback)

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=view.index, open=view["open"], high=view["high"],
        low=view["low"], close=view["close"], name=symbol,
    ))
    if show_ema and len(view) >= 200:
        for period, dash in ((20, "dot"), (50, "dash"), (200, "solid")):
            ema = view["close"].ewm(span=period, adjust=False).mean()
            fig.add_trace(go.Scatter(x=view.index, y=ema, name=f"EMA {period}",
                                     line=dict(dash=dash, width=1)))
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10),
                      xaxis_rangeslider_visible=False,
                      showlegend=False)
    fig.update_yaxes(tickformat=",.0f")
    st.plotly_chart(fig, use_container_width=True, key=f"sc_chart_{tag}")
    if show_vol:
        st.bar_chart(view["volume"], use_container_width=True, height=90)

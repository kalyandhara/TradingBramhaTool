"""Swing Edge Dashboard — a SwingEdge ``my-dashboard`` clone.

Presentation only — no new data source, no new signal, no verdict.

Layout (cloned from swingedge.info/my-dashboard, which is behind a Cloudflare
wall this session and was rebuilt from the desk's own SwingEdge design docs in
trading-wiki/):

  Header strip: SwingEdge logo · Screener ▼ · Sectors ▼ · Tools ▼ · More ▼ · 🔍 search
  Left sidebar: PRE-BUILT SCANNERS · TODAY'S FOCUS · BOARDS & WATCHLISTS
  Main area:  scanner title + Last Updated · Recently Viewed chips ·
              Watchlist Command Center card · SCANNER RESULTS card grid

Scanner results stay as cards (3-column grid, never a table — see the
scanner-results-card-presentation memory): structure is carried by sort order
(score desc) and tags only. No winner, no verdict on a card — context only.

The page is lazy: every heavy import lives inside render(), so adding it to the
desk_pages registry cannot slow down or break any other page.
"""
from __future__ import annotations

from datetime import date
from html import escape as _escape

import pandas as pd
import streamlit as st

import report_style as rs
import scanner_templates as sc
import scanner_daily_runner as sdr
import symbol_directory as symdir
import ui_tables as uit

# Lazy inside render(): portfolio_db, screener_pipeline, nse_universe,
# out_paths, plan_odds_labels — none of them are needed to define the module.

PAGE_TITLE = "Swing Edge Dashboard"
_LAST_UPDATED = date.today().strftime("%d %b %Y")

#: Sidebar sections mirroring SwingEdge's three left-rail groups.
SIDEBAR_GROUPS = {
    "PRE-BUILT SCANNERS": None,      # None => every scanner in sc.SCANNERS
    "TODAY'S FOCUS": None,
    "BOARDS & WATCHLISTS": [
        "Today's Scanner Movers",
        "Scanner Results",
        "Community Watchlist",
        "ETF Rotation Board",
    ],
}

#: Universe sources (same family as Scanner Hub's universe picker).
UNIVERSE_MODES = [
    "Full Market (Bhavcopy)",
    "Screener results",
    "Watchlist",
    "Index",
    "Manual symbols",
]

_INDEX_KEYS = {
    "NIFTY 500": "nifty500",
    "NIFTY 50": "nifty50",
    "NIFTY Bank": "niftybank",
    "NIFTY Midcap 150": "niftymidcap150",
    "NIFTY Smallcap 250": "niftysmallcap250",
}


# ── small pure helpers ──────────────────────────────────────────────────────


def _sym_clean(sym: str) -> str:
    return str(sym).strip().upper().replace(".NS", "")


def _initial(sym: str) -> str:
    s = _sym_clean(sym)
    return s[0] if s else "?"


def _action_links_html(sym: str) -> str:
    """Plain <a> icons riding in the card header (no layout cost per row)."""
    s = _sym_clean(sym)
    parts = []
    _an = uit.analyze_url(sym)
    if _an:
        parts.append(
            f'<a href="{_an}" target="_blank" rel="noopener" title="Analyze — Stock Analyzer"'
            f' style="display:inline-flex;align-items:center;justify-content:center;width:23px;height:23px;'
            f'border-radius:6px;text-decoration:none;font-size:12px;line-height:1;'
            f'background:{rs.TOKENS["surface_alt"]};color:{rs.TOKENS["accent"]};'
            f'border:1px solid {rs.TOKENS["border"]};">↗</a>'
        )
    _ch = uit.chart_url(sym)
    if _ch:
        parts.append(
            f'<a href="{_ch}" target="_blank" rel="noopener" title="Chart Tool"'
            f' style="display:inline-flex;align-items:center;justify-content:center;width:23px;height:23px;'
            f'border-radius:6px;text-decoration:none;font-size:12px;line-height:1;'
            f'background:{rs.TOKENS["surface_alt"]};color:{rs.TOKENS["accent"]};'
            f'border:1px solid {rs.TOKENS["border"]};">👁</a>'
        )
    _tv = f"https://www.tradingview.com/chart/?symbol=NSE%3A{s}"
    parts.append(
        f'<a href="{_tv}" target="_blank" rel="noopener" title="Open on TradingView"'
        f' style="display:inline-flex;align-items:center;justify-content:center;width:23px;height:23px;'
        f'border-radius:6px;text-decoration:none;font-size:12px;line-height:1;'
        f'background:{rs.TOKENS["surface_alt"]};color:{rs.TOKENS["accent"]};'
        f'border:1px solid {rs.TOKENS["border"]};">📈</a>'
    )
    _sc = f"https://www.screener.in/company/{s}/consolidated/"
    parts.append(
        f'<a href="{_sc}" target="_blank" rel="noopener" title="Open on Screener.in"'
        f' style="display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;'
        f'border-radius:6px;text-decoration:none;font-size:11px;line-height:1;'
        f'background:{rs.TOKENS["surface_alt"]};color:{rs.TOKENS["accent"]};'
        f'border:1px solid {rs.TOKENS["border"]};">S</a>'
    )
    return "".join(parts)


def _reasons_html(card: dict) -> str:
    """✓ reason bullets (SwingEdge's "WHY IT'S INTERESTING") plus plan-odds line."""
    import plan_odds_labels  # noqa: PLC0415 — local import keeps this page light
    reasons = [*card.get("reasons", []), *plan_odds_labels.card_lines(card.get("scanner_name", ""))]
    if not reasons:
        return ""
    lines = "".join(
        f'<div style="display:flex;align-items:baseline;margin-bottom:4px;font-size:12px;color:#5c4a3a;">'
        f'<span style="color:#166534;font-weight:700;margin-right:5px;flex-shrink:0;">✓</span>'
        f'{_escape(str(r))}</div>'
        for r in reasons
    )
    return (
        f'<div style="font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;'
        f'color:{rs.TOKENS["text_muted"]};margin:8px 0 4px;">WHY IT&#39;S INTERESTING:</div>{lines}'
    )


def _stats_html(card: dict) -> str:
    """Compact stats chips row under the identity (mirrors Scanner Hub).

    Reads whatever scalar fields the card carries (score, rs_rank, vol_x50d,
    price) rather than depending on a metrics module, so this page stays
    self-contained.
    """
    parts = []
    if card.get("score") is not None:
        parts.append(f"Score {int(round(card['score']))}")
    if card.get("rs_rank") is not None:
        parts.append(f"RS {int(round(card['rs_rank']))}")
    if card.get("vol_x50d") is not None:
        parts.append(f"Vol {card['vol_x50d']:.1f}×50d")
    if card.get("price") is not None:
        parts.append(f"CMP ₹{card['price']:.2f}")
    if not parts:
        return ""
    chips = "  ·  ".join(
        f'<span style="font-size:11px;color:{rs.TOKENS["text_muted"]}">{p}</span>'
        for p in parts
    )
    return f'<div style="font-size:11px;color:{rs.TOKENS["text_muted"]};margin-top:6px;">{chips}</div>'


# ── card rendering ──────────────────────────────────────────────────────────


def _render_card(card: dict, key_seq: list[int]) -> None:
    """One SwingEdge-style result card in the 3-column grid.

    Layout (commented in Scanner Hub's version):
      [avatar] [Symbol badge tags]      [score ring] [↗] [👁] [📈] [S]
      [stats chips row]
      [reasons]
    """
    sym = card["symbol"]
    sym_clean = _sym_clean(sym)
    pattern_type = card.get("pattern_type", card.get("scanner_name", "Scanner"))
    key_seq[0] += 1
    kseq = key_seq[0]

    tags = card.get("tags", [])
    tags_block = ""
    if tags:
        tags_html = "  ·  ".join(
            f'<span style="font-size:11px;color:{rs.TOKENS["text_muted"]}">{_escape(t)}</span>'
            for t in tags
        )
        tags_block = (f'<div style="margin-top:3px;font-size:11px;color:{rs.TOKENS["text_muted"]};">'
                      f'{tags_html}</div>')

    score = card.get("score")
    signal = card.get("signal")
    ring_html = ""
    if score is not None and signal is not None:
        fg, bg = rs.tone_colors("good" if score >= 65 else "neutral")
        ring_html = (
            f'<span style="display:inline-block;width:28px;height:28px;border-radius:50%;'
            f'background:{bg};color:#fff;border:3px solid {rs.TOKENS["surface"]};'
            f'display:flex;align-items:center;justify-content:center;font-size:11px;'
            f'font-weight:700;margin-left:6px;">{int(round(score))}</span>'
        )

    links_html = _action_links_html(sym)

    st.markdown(
        f'<div style="border:1px solid {rs.TOKENS["border"]};border-radius:12px;padding:14px 16px;'
        f'margin-bottom:8px;background:#fffdfa;box-shadow:0 1px 3px rgba(120,80,40,0.06);">'
        f'<div style="display:flex;align-items:center;gap:10px;margin-bottom:6px;flex-wrap:wrap;">'
        f'<div style="width:34px;height:34px;border-radius:8px;flex-shrink:0;'
        f'background:linear-gradient(135deg,#fbbf24,#ea580c);color:#fff;'
        f'display:flex;align-items:center;justify-content:center;font-weight:700;font-size:15px;">'
        f'{_initial(sym)}</div>'
        f'<div style="flex:1 1 150px;min-width:130px;">'
        f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;">'
        f'<span style="font-size:15px;font-weight:700;color:{rs.TOKENS["text"]};">{sym_clean}</span>'
        f'<span style="background:#fff1e0;color:#c2410c;padding:1px 8px;border-radius:99px;font-size:11px;font-weight:600;">'
        f'{_escape(pattern_type)}</span>'
        f'</div>'
        f'{tags_block}'
        f'</div>'
        f'<div style="display:flex;align-items:center;flex-shrink:0;gap:2px;flex-wrap:wrap;justify-content:flex-end;margin-left:auto;">'
        f'{ring_html}{links_html}'
        f'</div>'
        f'</div>'
        f'{_stats_html(card)}'
        f'{_reasons_html(card)}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Action buttons row — Streamlit widgets under each card.
    _b1, _b2, _b3, _b4 = st.columns(4)
    with _b1:
        if st.button("★", key=f"sd_s_{sym_clean}_{kseq}",
                     help=f"Save {sym_clean} to scanner hits",
                     width="stretch"):
            import portfolio_db as db  # noqa: PLC0415 — local import
            db.save_scanner_hit(sym_clean, card.get("scanner_name", ""), pattern_type)
            st.toast(f"★ Saved {sym_clean}")
    with _b2:
        if st.button("♥", key=f"sd_wl_{sym_clean}_{kseq}",
                     help=f"Add {sym_clean} to Watchlist",
                     width="stretch"):
            import portfolio_db as db  # noqa: PLC0415 — local import
            db.add_watchlist_symbol(sym_clean, f"Swing Edge Dashboard — {card.get('scanner_name', '')}")
            st.toast(f"♥ {sym_clean} → Watchlist")
    with _b3:
        if st.button("↗", key=f"sd_an_{sym_clean}_{kseq}",
                     help=f"Open {sym_clean} in Stock Analyzer",
                     width="stretch"):
            st.session_state["current_page"] = "Stock Analyzer"
            st.session_state["sa_symbol_override"] = sym_clean
            st.rerun()
    with _b4:
        if st.button("⊕", key=f"sd_ro_{sym_clean}_{kseq}",
                     help=f"Add {sym_clean} to Analyzer Roster",
                     width="stretch"):
            roster = st.session_state.setdefault("sa_roster", [])
            if sym_clean not in roster:
                roster.append(sym_clean)
            st.toast(f"⊕ {sym_clean} → Roster ({len(roster)})")


# ── universe + run ─────────────────────────────────────────────────────────


def _fetch_fn_for(scanner_name: str):
    """Per-symbol OHLCV fetch fn for run_scanner (Scanner Hub pattern)."""
    import screener_pipeline as sp  # noqa: PLC0415 — local import
    if sc.SCANNERS.get(scanner_name, {}).get("needs_full_history"):
        def _full(symbol: str):
            from screener_pipeline import fetch_ohlcv  # noqa: PLC0415
            return fetch_ohlcv(symbol, days=6000)
        return _full
    from screener_pipeline import fetch_ohlcv  # noqa: PLC0415
    return fetch_ohlcv


def _build_universe(mode: str, *, bhav_top_n: int) -> list[str]:
    """Universe for the chosen mode (Scanner Hub's sources, reused)."""
    if mode == "Full Market (Bhavcopy)":
        from screener_pipeline import fetch_bhavcopy_top_volume  # noqa: PLC0415
        return fetch_bhavcopy_top_volume(bhav_top_n)
    if mode == "Screener results":
        res = st.session_state.get("screener_results")
        if res is None or getattr(res, "empty", True):
            return []
        return sorted(res["Symbol"].unique().tolist())
    if mode == "Watchlist":
        import portfolio_db as db  # noqa: PLC0415 — local import
        wl = db.get_watchlist()
        if wl is None or wl.empty:
            return []
        return sorted(wl["symbol"].dropna().unique().tolist())
    if mode == "Index":
        return []  # filled by the index selectbox below
    if mode == "Manual symbols":
        return []  # filled by the text area below
    return []


def _benchmark_df():
    import screener_pipeline as sp  # noqa: PLC0415
    try:
        return sp.fetch_nifty50(days=300)
    except Exception:
        return None


# ── render ─────────────────────────────────────────────────────────────────


def _search_box(key: str, placeholder: str = "Search any NSE stock…") -> None:
    """Top-right search: reuse the symbol_search component, fall back to a box."""
    import pathlib
    import streamlit.components.v1 as components
    path = pathlib.Path(__file__).resolve().parent.parent / "components" / "symbol_search"
    comp = None
    try:
        if (path / "index.html").exists():
            comp = components.declare_component("tb_sd_search", path=str(path))
    except Exception:
        comp = None
    if comp is not None:
        picked = comp(options=[], placeholder=placeholder, theme="light", key=key, default=None)
        if isinstance(picked, dict) and picked.get("symbol"):
            st.session_state["sd_search_pick"] = str(picked["symbol"]).upper()
    else:
        st.text_input(placeholder, key=key, label_visibility="collapsed")


def render() -> None:
    """Full Swing Edge Dashboard page."""

    # ── Header strip ──────────────────────────────────────────────────────
    t = rs.TOKENS
    st.markdown(
        f'<div style="display:flex;align-items:center;justify-content:space-between;'
        f'padding:6px 4px 10px;border-bottom:1px solid {t["border_strong"]};margin-bottom:8px;">'
        f'<div style="display:flex;align-items:center;gap:10px;">'
        f'<div style="width:28px;height:28px;border-radius:6px;background:linear-gradient(135deg,#fbbf24,#ea580c);'
        f'color:#fff;display:flex;align-items:center;justify-content:center;font-weight:800;">S</div>'
        f'<div style="font-weight:800;color:{t["text"]};font-size:17px;letter-spacing:.02em;">Swing Edge</div>'
        f'</div>'
        f'<nav style="display:flex;gap:14px;font-size:13px;color:{t["text_muted"]};">'
        f'<span style="cursor:pointer;">Screener ▼</span>'
        f'<span style="cursor:pointer;">Sectors ▼</span>'
        f'<span style="cursor:pointer;">Tools ▼</span>'
        f'<span style="cursor:pointer;">More ▼</span>'
        f'</nav>'
        f'</div>',
        unsafe_allow_html=True,
    )
    _search_box("sd_header_search")

    # ── Body: left sidebar + main content ─────────────────────────────────
    sidebar, main = st.columns([1, 3.2], gap="small")

    with sidebar:
        st.markdown(
            f'<div style="font-size:10px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;'
            f'color:{t["text_muted"]};margin-bottom:6px;">Left rail</div>',
            unsafe_allow_html=True,
        )

        # Scanner list, grouped by category (PRE-BUILT SCANNERS).
        by_cat: dict[str, list[str]] = {}
        for name, spec in sc.SCANNERS.items():
            by_cat.setdefault(spec.get("category", "Pattern"), []).append(name)

        selected = st.session_state.get("sd_scanner")
        if selected not in sc.SCANNERS:
            selected = next(iter(sc.SCANNERS))
            st.session_state["sd_scanner"] = selected

        st.markdown(
            f'<div style="font-size:11px;font-weight:700;text-transform:uppercase;color:{t["text_muted"]};'
            f'margin:10px 0 6px;">PRE-BUILT SCANNERS</div>',
            unsafe_allow_html=True,
        )
        for cat in ["Pattern", "Momentum", "Trend", "Entry", "Risk"]:
            if cat not in by_cat:
                continue
            st.markdown(
                f'<div style="font-size:10px;font-weight:700;text-transform:uppercase;color:{t["text_muted"]};'
                f'margin:10px 0 4px;">{cat}</div>', unsafe_allow_html=True)
            for _cname in by_cat[cat]:
                _is_sel = _cname == selected
                _desc = sc.SCANNERS[_cname]["description"]
                _short = (_desc[:70] + "…") if len(_desc) > 70 else _desc
                _border = (f"2px solid {t['accent']}" if _is_sel else f"1px solid {t['border']}")
                _bg = t["accent_soft"] if _is_sel else t["surface"]
                st.markdown(
                    f'<div style="border:{_border};border-radius:8px;padding:8px 10px;margin-bottom:6px;'
                    f'background:{_bg};cursor:pointer;">'
                    f'<div style="font-size:12.5px;font-weight:{"700" if _is_sel else "600"};'
                    f'color:{t["accent"] if _is_sel else t["text"]};margin-bottom:3px;line-height:1.3;">'
                    f'{_cname}</div>'
                    f'<div style="font-size:10.5px;color:{t["text_muted"]};line-height:1.4;">{_short}</div>'
                    f'</div>', unsafe_allow_html=True)
                if st.button(
                    "▶  Run" if _is_sel else "▶",
                    key=f"sd_run_{_cname}",
                    help=f"Select and run {_cname}",
                    type="primary" if _is_sel else "secondary",
                    width="stretch",
                ):
                    st.session_state["sd_scanner"] = _cname
                    st.session_state["sd_run_now"] = _cname

        st.divider()
        st.markdown(
            f'<div style="font-size:11px;font-weight:700;text-transform:uppercase;color:{t["text_muted"]};'
            f'margin:10px 0 6px;">TODAY&#39;S FOCUS</div>', unsafe_allow_html=True)
        st.caption("Same scanner list, today's emphasis. Pick one above to run.")

        st.divider()
        st.markdown(
            f'<div style="font-size:11px;font-weight:700;text-transform:uppercase;color:{t["text_muted"]};'
            f'margin:10px 0 6px;">BOARDS &amp; WATCHLISTS</div>', unsafe_allow_html=True)
        for _item in SIDEBAR_GROUPS["BOARDS & WATCHLISTS"]:
            st.button(_item, key=f"sd_board_{_item}", width="stretch",
                      help=f"Open {_item}")

    with main:
        scanner_name = st.session_state.get("sd_scanner", selected)
        st.subheader(scanner_name)
        st.caption(f"Last Updated: {_LAST_UPDATED} · results scored by {scanner_name}, highest score first")

        # Recently Viewed chips (session symbols).
        recent = [s for s in st.session_state.get("sd_recently_viewed", []) if s]
        if recent:
            chips = " ".join(
                f'<span style="display:inline-block;font-size:11px;font-weight:600;background:{t["surface"]};'
                f'border:1px solid {t["border"]};border-radius:4px;padding:1px 6px;margin:1px 4px 1px 0;'
                f'color:{t["text"]};">{s}</span>' for s in recent[:8]
            )
            st.markdown(
                f'<div style="margin:6px 0 2px;font-size:10px;font-weight:700;text-transform:uppercase;'
                f'color:{t["text_muted"]};">Recently Viewed</div>{chips}', unsafe_allow_html=True)

        # Watchlist Command Center card.
        st.markdown(
            f'<div style="border:1px solid {t["border"]};border-radius:10px;padding:10px 12px;margin:10px 0 14px;'
            f'background:{t["surface_alt"]};">'
            f'<div style="font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:{t["text_muted"]};'
            f'margin-bottom:6px;">Watchlist Command Center</div>'
            f'<div style="font-size:12px;color:{t["text_body"]};">★ star any card to save it as a scanner hit · '
            f'♥ adds it to your Watchlist · ↗ opens it in the Stock Analyzer · ⊕ queues it in the Analyzer roster.</div>'
            f'</div>', unsafe_allow_html=True)

        # Universe picker.
        uni_mode = st.radio(
            "Universe", UNIVERSE_MODES, index=0,
            key="sd_universe_mode", horizontal=True,
            help="Where to look for matches for the selected scanner.",
        )
        universe: list[str] = []
        if uni_mode == "Full Market (Bhavcopy)":
            top_n = st.slider("Top N by traded value", 50, 5000, 300, 50, key="sd_bhav_top_n")
            if st.button("Load Market Universe", key="sd_load_bhav", width="stretch"):
                with st.spinner("Fetching NSE bhavcopy…"):
                    try:
                        universe = _build_universe(uni_mode, bhav_top_n=top_n)
                        st.session_state["sd_universe"] = universe
                    except Exception as exc:
                        st.error(f"Bhavcopy fetch failed: {exc}")
            universe = st.session_state.get("sd_universe", [])
            st.caption(f"{len(universe)} symbols loaded" if universe
                       else "Click Load Market Universe, then Run Scanner.")
        elif uni_mode == "Screener results":
            universe = _build_universe(uni_mode, bhav_top_n=300)
            st.caption(f"Universe: {len(universe)} stocks from screener" if universe
                       else "No screener results yet — run the Daily Screener Pipeline first.")
        elif uni_mode == "Watchlist":
            universe = _build_universe(uni_mode, bhav_top_n=300)
            st.caption(f"Universe: {len(universe)} watchlist names" if universe
                       else "Watchlist is empty — add names from the Stock Analyzer or card ♥ buttons.")
        elif uni_mode == "Index":
            _idx = st.selectbox("Index", list(_INDEX_KEYS), key="sd_index")
            if st.button("Load Index Constituents", key="sd_load_index", width="stretch"):
                import nse_universe as nu  # noqa: PLC0415 — local import
                try:
                    universe = nu.symbols(_INDEX_KEYS[_idx])
                    st.session_state["sd_universe"] = universe
                except Exception as exc:
                    st.error(f"Index fetch failed: {exc}")
            universe = st.session_state.get("sd_universe", [])
            st.caption(f"Universe: {len(universe)} {_idx} constituents" if universe
                       else f"No constituents loaded for {_idx}.")
        else:
            raw = st.text_area("Symbols (comma / newline)", key="sd_manual", height=80)
            universe = [s.strip().upper() for s in raw.replace(",", "\n").splitlines() if s.strip()]

        # Cached results for this scanner.
        import portfolio_db as db  # noqa: PLC0415 — local import
        _cached_dates = db.get_scanner_run_dates(scanner_name)
        if _cached_dates:
            with st.expander(f"Cached results — {len(_cached_dates)} run(s) stored", expanded=False):
                _load_date = st.selectbox("Load results from", _cached_dates, key="sd_cache_date")
                _c1, _c2 = st.columns(2)
                if _c1.button("Load from cache", key="sd_cache_load", type="primary", width="stretch"):
                    _cached = db.get_scanner_run(scanner_name, _load_date)
                    if _cached:
                        st.session_state["sd_results"] = _cached
                        st.session_state["sd_scanner_ran"] = scanner_name
                        st.session_state["sd_cache_loaded_date"] = _load_date
                        st.rerun()
                    else:
                        st.warning("Cache entry is empty — run the scanner to populate it.")
                if _c2.button("Delete this cache entry", key="sd_cache_del", width="stretch"):
                    db.delete_scanner_run(scanner_name, _load_date)
                    st.rerun()

        # Run trigger.
        run_now = st.session_state.pop("sd_run_now", None)
        _run_clicked = st.button("Run Scanner", type="primary", key="sd_run", width="stretch")
        if run_now:
            scanner_name = run_now
            st.session_state["sd_scanner"] = scanner_name
            _run_clicked = True

        if _run_clicked:
            if not universe:
                st.warning("No universe loaded — pick a source above and load it first.")
            else:
                bench_df = _benchmark_df()
                with st.spinner(f"Running {scanner_name} over {len(universe)} symbols…"):
                    try:
                        hits = sdr.scan_one(scanner_name, universe, _fetch_fn_for,
                                            bench_df)
                    except Exception as exc:
                        hits = []
                        st.error(f"Scan failed: {exc}")
                for h in hits:
                    h.setdefault("scanner_name", scanner_name)
                st.session_state["sd_results"] = hits
                st.session_state["sd_scanner_ran"] = scanner_name
                if hits:
                    try:
                        db.save_scanner_run(scanner_name, hits)
                    except Exception:
                        pass
                st.success(f"{scanner_name}: {len(hits)} hit{'s' if len(hits) != 1 else ''}.")

        # ── Results card grid ─────────────────────────────────────────────
        hits = st.session_state.get("sd_results")
        ran_for = st.session_state.get("sd_scanner_ran", "")
        if hits is None:
            st.info("Choose a scanner on the left and click **Run Scanner**.")
        elif ran_for != scanner_name:
            st.info(f"Last run was for **{ran_for}**. Click **Run Scanner** to scan with **{scanner_name}**.")
        elif not hits:
            st.info(f"No stocks matched **{scanner_name}** in this universe.")
        else:
            if st.session_state.get("sd_cache_loaded_date"):
                st.caption(f"Showing cached results from **{st.session_state['sd_cache_loaded_date']}** — "
                           f"run the scanner again to refresh.")
            grid_cols = st.columns(3)
            key_seq = [0]
            for _ci, card in enumerate(hits):
                with grid_cols[_ci % 3]:
                    # Remember the symbol as recently viewed when it lands on screen.
                    rv = st.session_state.setdefault("sd_recently_viewed", [])
                    sym_c = _sym_clean(card["symbol"])
                    if sym_c not in rv:
                        rv.insert(0, sym_c)
                        st.session_state["sd_recently_viewed"] = rv[:24]
                    _render_card(card, key_seq)

"""Home → What moved today: the Pre-Open Gaps card.

Reads tools/preopen.db only (written by preopen_job, Scheduler Hub job
`preopen_daily`); the ↻ button is the one place it fetches. Each gapper shows its
reason as a trust badge: EX-DATE (corporate action), FILED · <bucket> (NSE
filing in the window), DEAL (bulk/block deal), CLUSTER · <sector> (sector moving
together in the auction), or NO REASON ON RECORD. Nothing is model-generated.

`header_state`, `card_model` and `card_text` are pure and tested
(test_pre_open_gaps.py); `render` only lays them out.
"""
from __future__ import annotations

from evidence_chip import evidence_chip, evidence_label

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from urllib.parse import quote

import functools
import html as _html
from pathlib import Path

import pandas as pd

import report_style as rs

FINAL_AFTER = time(9, 8)
FOOTER = ("Reasons are filings, corporate actions, deals or sector clusters on record — "
          "a reason on record is not proof of cause. No reason is model-generated.")
BADGE = {"T0": ":orange-badge[EX-DATE]", "T1": ":green-badge[FILED · {bucket}]",
         "T1b": ":blue-badge[DEAL]", "T2": ":violet-badge[CLUSTER · {sector}]",
         "NONE": ":gray-badge[NO REASON ON RECORD]"}
_DASH = "—"
_BADGE_TEXT = re.compile(r":\w+-badge\[([^\]]*)\]")
#: Markdown / Streamlit-directive characters. Filing text and corporate-action
#: subjects are written by companies, not by this desk: escaped so a filing cannot
#: inject a link, a fake badge (:green-badge[…]), LaTeX ($…$) or emphasis.
_MD_SPECIAL = re.compile(r"([\\`*_\[\]()#+\-!:<>|~${}])")
#: Badge colour → pill foreground. CLUSTER's violet has no report_style token;
#: #6d28d9 reads 7.1:1 on white, 7.0:1 on the cream surface (AA is 4.5).
_PILL_FG = {"orange": rs.TOKENS["accent"], "green": rs.TOKENS["good"],
            "blue": rs.TOKENS["info"], "violet": "#6d28d9", "gray": rs.TOKENS["absent"]}
_BADGE_PARTS = re.compile(r":(\w+)-badge\[([^\]]*)\]")
_SPARK_COLOUR = rs.TOKENS["info"]
#: Beyond html.escape: entities for the characters Streamlit's markdown layer
#: would otherwise act on ($…$ LaTeX, :x-badge[…] directives, emphasis).
_HTML_EXTRA = str.maketrans({"$": "&#36;", ":": "&#58;", "[": "&#91;", "]": "&#93;",
                             "*": "&#42;", "_": "&#95;", "`": "&#96;", "\\": "&#92;",
                             "~": "&#126;"})


def md_escape(text) -> str:
    """Backslash-escape every Markdown/Streamlit-directive character."""
    return _MD_SPECIAL.sub(r"\\\1", str(text or ""))


def html_escape(text) -> str:
    """HTML-escape company-written text for the gaps table: tags, quotes and the
    markdown/directive characters all become entities, so a filing can inject
    neither markup nor a fake badge, link or LaTeX."""
    return _html.escape(str(text or ""), quote=True).translate(_HTML_EXTRA)


def safe_url(url) -> str | None:
    """http(s) only, with spaces and parentheses percent-encoded; anything else → None."""
    from urllib.parse import urlsplit
    u = str(url or "").strip()
    if not u or urlsplit(u).scheme.lower() not in ("http", "https"):
        return None
    return quote(u, safe=":/?#&=%.,~@!$'*+;-_")


def spark_svg(closes: list[float] | None, *, w: int = 64, h: int = 18) -> str:
    """Inline SVG sparkline from stored closes (watch_rail.read_sparks) — no live
    fetch, no matplotlib. Empty string when there are too few points, so the
    cell renders blank rather than a broken image."""
    vals = [float(v) for v in (closes or []) if _isnum(v)]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = (w - 4) / (len(vals) - 1)
    pts = [(2 + i * step, 2 + (h - 4) * (1 - (v - lo) / span)) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    cx, cy = pts[-1]
    colour = _SPARK_COLOUR
    return (f'<svg class="pog-spark" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'aria-hidden="true"><polyline points="{line}" fill="none" stroke="{colour}" '
            f'stroke-width="1.2" stroke-linejoin="round"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.8" fill="{colour}"/></svg>')


@dataclass
class CardModel:
    title: str
    subtitle: str
    state: tuple[str, str]
    up: list[dict] = field(default_factory=list)
    down: list[dict] = field(default_factory=list)
    ex_date: list[dict] = field(default_factory=list)
    footer_counts: str = ""


def _isnum(v) -> bool:
    try:
        return v is not None and not math.isnan(float(v))
    except (TypeError, ValueError):
        return False


def _pct(x) -> str:
    return _DASH if not _isnum(x) else f"{'+' if float(x) >= 0 else '−'}{abs(float(x)):.1f}%"


def _cr(v) -> str:
    return f"{float(v) / 1e7:,.1f}" if _isnum(v) else _DASH


def _ts(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def header_state(trade_date: str, updated_at: datetime | None, now_ist: datetime) -> tuple[str, str]:
    """INDICATIVE before 09:08 IST; FINAL on today's IST date; else 'Session of DD-Mon'."""
    if updated_at is not None and updated_at.time() < FINAL_AFTER:
        return "INDICATIVE", f"Indicative · auction not settled · {updated_at:%H:%M:%S} IST"
    if trade_date == now_ist.date().isoformat():
        return "FINAL", f"Auction final · {updated_at:%H:%M:%S} IST" if updated_at else "Auction final"
    d = datetime.fromisoformat(trade_date)
    return "SESSION_OF", f"Session of {d:%d-%b}"


def run_error_note(run: dict | None) -> str | None:
    """The day's run error, shown on the card — only when that day had an error.

    Called by `render()` with `ps.last_run_for(day)`; the `runs` row carries
    {trade_date, run_at, n_rows, n_card, error}. A None error means the day ran
    cleanly, so the note is None (fix 3c).
    """
    if not run:
        return None
    err = run.get("error")
    if not err:
        return None
    return f"Pre-open capture for {run.get('trade_date', '?')}: {err}"


def _badge(tier, bucket) -> str:
    tmpl = BADGE.get(tier if isinstance(tier, str) else "NONE", BADGE["NONE"])
    b = bucket if isinstance(bucket, str) and bucket else ""
    return tmpl.format(bucket=b, sector=b)


def _day(held, filled) -> str:
    if not _isnum(held):
        return "after close"
    word = "held" if bool(held) else "faded"
    return f"{word} · filled" if _isnum(filled) and bool(filled) else word


def card_model(card: pd.DataFrame, reasons: pd.DataFrame, *, fo_only: bool,
               now_ist: datetime) -> CardModel:
    """Card rows = snapshot rows carrying a primary reason (the job's card filter)."""
    trade_date = str(card["trade_date"].iloc[0]) if "trade_date" in card and len(card) else now_ist.date().isoformat()
    upd = max((t for t in (_ts(v) for v in card.get("updated_at", [])) if t), default=None)
    state = header_state(trade_date, upd, now_ist)
    on_card = card[card["reason_tier"].notna()] if len(card) else card
    if fo_only and len(on_card):
        on_card = on_card[on_card["fo"].astype(bool)]
    rows = []
    for r in on_card.itertuples():
        badge = _badge(r.reason_tier, r.reason_bucket)
        if bool(r.ca_flag) and r.reason_tier != "T0":
            badge = f"{BADGE['T0']} {badge}"
        rows.append({"symbol": r.symbol, "badge": badge,
                     "text": r.reason_text if isinstance(r.reason_text, str) and r.reason_tier != "NONE" else "",
                     "url": r.reason_url if isinstance(r.reason_url, str) and r.reason_url else None,
                     "gap": float(r.adj_gap_pct), "auction_cr": _cr(r.auction_value),
                     "to_avg_cr": _cr(r.to_avg), "mcap_cr": _cr(r.mcap),
                     "day": _day(r.held, r.gap_filled), "tier": r.reason_tier,
                     "link": f"?nav=analyze&symbol={quote(str(r.symbol))}"})
    up = sorted((x for x in rows if x["gap"] > 0), key=lambda x: -abs(x["gap"]))
    down = sorted((x for x in rows if x["gap"] < 0), key=lambda x: -abs(x["gap"]))
    ex = []
    if len(card):
        on = set(on_card["symbol"]) if len(on_card) else set()
        for r in card[(card["ca_flag"].astype(bool)) & (card["series"] == "EQ") & card["iep"].notna()].itertuples():
            if r.symbol in on:
                continue
            adjusted = _isnum(r.gap_pct) and _isnum(r.adj_gap_pct) and abs(r.gap_pct - r.adj_gap_pct) > 1e-9
            tail = (f"raw {_pct(r.gap_pct)} → adjusted {_pct(r.adj_gap_pct)}" if adjusted
                    else f"raw {_pct(r.gap_pct)} — not adjusted")
            ex.append({"symbol": r.symbol, "text": f"Ex-date: {r.ca_subjects or 'corporate action'} — {tail}"})
    tiers = [x["tier"] for x in rows]
    footer = (f"{len(rows)} gaps · {tiers.count('T1')} filed · {tiers.count('T1b')} deal · "
              f"{tiers.count('T2')} cluster · {tiers.count('NONE')} no reason on record")
    sub = f"EQ · |adjusted gap| ≥ 2% · auction ≥ ₹1 Cr or F&O{' · F&O only' if fo_only else ''}"
    return CardModel(title=f"Pre-Open Gaps · {datetime.fromisoformat(trade_date):%a %d-%b-%Y}",
                     subtitle=sub, state=state, up=up, down=down, ex_date=ex, footer_counts=footer)


def card_text(m: CardModel) -> str:
    """Plain text for Copy: header, one line per row, footer copy."""
    def line(r):
        tag = " ".join(t.replace(" · ", "·") for t in _BADGE_TEXT.findall(r["badge"]))
        return f"{r['symbol']:<12} {_pct(r['gap']):>7}  {tag}  {r['text']}".rstrip()
    out = [m.title, m.state[1], m.subtitle, ""]
    out += [f"▲ Gapping up ({len(m.up)})"] + [line(r) for r in m.up]
    out += ["", f"▼ Gapping down ({len(m.down)})"] + [line(r) for r in m.down]
    if m.ex_date:
        out += [""] + [f"ⓘ {e['symbol']}: {e['text']}" for e in m.ex_date]
    out += ["", m.footer_counts, f"{FOOTER} {evidence_label('unmeasured', 'Attention list')}."]
    return "\n".join(out)


_COLS = (("Symbol", "sym", "148px"), ("", "spark", "72px"), ("Gap", "num", "92px"),
         ("Reason", "reason", "auto"), ("Auction ₹Cr", "num", "92px"),
         ("T/O avg ₹Cr", "num", "92px"), ("MCap ₹Cr", "num", "96px"), ("Day", "day", "96px"))


def table_css() -> str:
    """The gaps table's <style> block. Mount it in its OWN st.markdown call: the
    desk's global CSS hides any markdown container that holds a <style>, so a
    table sharing that block would be hidden with it."""
    t = rs.TOKENS
    return (
        "<style>"
        f".pog{{width:100%;table-layout:fixed;border-collapse:collapse;font-size:13.5px;"
        f"font-family:{rs.SANS};color:{t['text']};margin:2px 0 6px}}"
        f".pog th{{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;"
        f"color:{t['text_muted']};text-align:left;padding:6px 8px;"
        f"border-bottom:1px solid {t['border_strong']};white-space:nowrap;background:{t['surface_alt']}}}"
        f".pog td{{padding:4px 8px;height:30px;border-bottom:1px solid {t['border']};"
        "vertical-align:middle;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"
        "line-height:18px}"
        ".pog th,.pog td{border-left:none;border-right:none;border-top:none}"
        ".pog th.num,.pog td.num{text-align:right}"
        f".pog td.num{{font-family:{rs.MONO};font-variant-numeric:tabular-nums;"
        f"color:{t['text_muted']};font-size:12.5px}}"
        f".pog td.na{{color:{t['absent']};opacity:.7}}"
        f".pog td.day{{color:{t['text_muted']};font-size:12.5px}}"
        f".pog tr.row:hover td{{background:{t['surface_alt']}}}"
        f".pog a.sym{{font-weight:700;color:{t['info']};text-decoration:none}}"
        ".pog a.sym:hover{text-decoration:underline}"
        ".pog a.chartbtn{margin-left:6px;text-decoration:none;font-size:12px;opacity:.45;"
        "filter:grayscale(1)}"
        ".pog a.chartbtn:hover,.pog tr.row:hover a.chartbtn{opacity:1;filter:none}"
        f".pog a.wl{{margin-left:6px;text-decoration:none;font-size:14px;cursor:pointer;"
        f"color:{t['text_muted']}}}"
        f".pog a.wl:hover,.pog a.wl.on{{color:{t['risk']}}}"
        ".pog a.wl.on{cursor:default}"
        f".pog a.src{{color:{t['info']};text-decoration:none;margin-left:4px}}"
        ".pog td.spark{padding:0 4px;line-height:0}"
        ".pog .pill{display:inline-block;font-size:10.5px;font-weight:600;letter-spacing:.04em;"
        "text-transform:uppercase;padding:1px 6px;border:1px solid currentColor;"
        "border-radius:999px;margin-right:6px;line-height:16px;vertical-align:1px}"
        ".pog .pill.none{border-style:dashed;font-weight:500;text-transform:none;letter-spacing:0}"
        f".pog .rtext{{color:{t['text_body']}}}"
        ".pog td.gap{text-align:right;padding-right:10px}"
        f".pog .chip{{display:inline-block;min-width:58px;text-align:right;font-family:{rs.MONO};"
        "font-variant-numeric:tabular-nums;font-weight:700;font-size:12.5px;padding:1px 6px;"
        "border-radius:4px;line-height:17px}"
        ".pog .bar{height:2px;border-radius:1px;margin:1px 0 0 auto;opacity:.55}"
        ".pog tr.grp td{height:24px;padding:3px 8px;font-size:11px;font-weight:700;"
        "letter-spacing:.08em;text-transform:uppercase;border-bottom:none}"
        f".pog tr.grp.up td{{background:{t['good_soft']};color:{t['good']}}}"
        f".pog tr.grp.down td{{background:{t['risk_soft']};color:{t['risk']}}}"
        f".pog tr.grp.ex td{{background:{t['accent_soft']};color:{t['accent']}}}"
        f".pog tr.empty td{{color:{t['absent']};font-style:italic}}"
        f".pog td.extext{{color:{t['text_body']}}}"
        "</style>")


def _pills(badge: str) -> str:
    out = []
    for colour, label in _BADGE_PARTS.findall(badge or ""):
        fg = _PILL_FG.get(colour, rs.TOKENS["absent"])
        if label == "NO REASON ON RECORD":
            out.append(f'<span class="pill none" style="color:{fg}">— none on record</span>')
        else:
            out.append(f'<span class="pill" style="color:{fg}">'
                       f'{html_escape(label.replace("_", " "))}</span>')
    return "".join(out)


def _num_td(v: str) -> str:
    return f'<td class="num na">{_DASH}</td>' if v == _DASH else f'<td class="num">{html_escape(v)}</td>'


def _watch_btn(sym: str, watched: bool) -> str:
    """The row's heart. Markdown HTML cannot run script, so the click is picked
    up by the gap_watch component (`watch_bridge`)."""
    s = html_escape(sym)
    tip = f"{s} is on your watchlist" if watched else f"Add {s} to your watchlist"
    return (f'<a class="wl{" on" if watched else ""}" data-sym="{s}" title="{tip}">'
            f'{"♥" if watched else "♡"}</a>')


def _row_html(r: dict, spark: dict, gmax: float, with_spark: bool,
              watched: frozenset | set = frozenset()) -> str:
    sym = html_escape(r["symbol"])
    link = html_escape(r["link"])
    up = r["gap"] > 0
    fg, bg = rs.tone_colors("good" if up else "risk")
    width = 100.0 * abs(r["gap"]) / gmax if gmax else 0.0
    gap = (f'<span class="chip" style="color:{fg};background:{bg}">{html_escape(_pct(r["gap"]))}</span>'
           f'<div class="bar" style="width:{width:.0f}%;max-width:58px;background:{fg}"></div>')
    text = r["text"] or ""
    url = safe_url(r["url"])
    reason = _pills(r["badge"])
    if text:
        reason += f'<span class="rtext">{html_escape(text)}</span>'
    if url:
        reason += (f'<a class="src" href="{html_escape(url)}" target="_blank" '
                   f'rel="noopener noreferrer" title="Open the filing">↗</a>')
    tip = f' title="{html_escape(text)}"' if text else ""
    return ('<tr class="row">'
            f'<td class="symcell"><a class="sym" href="{link}" target="_self" '
            f'data-chart="{html_escape(_chart_symbol(r["symbol"]))}" '
            f'data-gap="{html_escape(_pct(r["gap"]))}">{sym}</a>{_chart_btn(r["symbol"])}'
            f'{_watch_btn(r["symbol"], str(r["symbol"]).upper() in watched)}</td>'
            + (f'<td class="spark">{spark[r["symbol"]]}</td>' if with_spark else "")
            + f'<td class="gap">{gap}</td>'
            f'<td class="reason"{tip}>{reason}</td>'
            f'{_num_td(r["auction_cr"])}{_num_td(r["to_avg_cr"])}{_num_td(r["mcap_cr"])}'
            f'<td class="day">{html_escape(r["day"])}</td></tr>')


def _chart_btn(sym) -> str:
    """📈 → the desk's chart tool (:5001) in the one reused `tb_chart_tool`
    window, as the watch_rail tables do. A plain link (works without script);
    gap_hover.js upgrades the click to the sized popup."""
    import ui_tables as uit
    url = safe_url(uit.chart_url(sym))
    if not url:
        return ""
    return (f'<a class="chartbtn" href="{html_escape(url)}" target="tb_chart_tool" '
            'title="Open in the chart tool (new window)" aria-label="Open chart">&#x1F4C8;</a>')


def _chart_symbol(sym) -> str:
    """The :5001 chart server's ticker (bare NSE name → `.NS`), as watch_rail."""
    import watch_rail as _wr
    return _wr.chart_symbol(sym)


#: The hover chart script (B-180 card for this table), injected once per page.
_HOVER_JS = Path(__file__).resolve().parent.parent / "components" / "gap_hover.js"


def hover_bridge_html(cfg: dict, js: str) -> str:
    """The zero-height component body that installs `gap_hover.js` in the parent
    page (once — the script guards itself) and refreshes its config every run.
    The JS and config travel as JSON literals, never spliced as raw text."""
    import json
    payload = json.dumps({"cfg": cfg, "js": js}).replace("</", r"<\/")
    return ("<script>(function(){var d=" + payload + ";var P=window.parent;"
            "P.__tbGapHoverCfg=d.cfg;"
            "if(!P.document.getElementById('tb-gap-hover-js')){"
            "var s=P.document.createElement('script');s.id='tb-gap-hover-js';"
            "s.textContent=d.js;P.document.head.appendChild(s);}})();</script>")


def hover_bridge() -> None:
    """Mount the hover chart for the gaps table. Silent no-op when the script
    file is missing — the table still works, just without the overlay."""
    import streamlit as st
    import streamlit.components.v1 as components
    import ui_tables as uit
    try:
        js = _HOVER_JS.read_text(encoding="utf-8")
    except OSError:
        return
    t = rs.TOKENS
    cfg = {"chart_api": "http://localhost:5001/api/ohlcv",
           "analyze_base": uit.DASHBOARD_BASE + "/?nav=analyze&symbol=",
           "good": rs.tone_colors("good")[0], "risk": rs.tone_colors("risk")[0],
           "theme": {"surface": t["surface"], "border": t["border"], "text": t["text"],
                     "muted": t["text_muted"], "link": t["info"], "grid": t["surface_alt"],
                     "sma20": t["info"], "sma50": t["accent"]}}
    components.html(hover_bridge_html(cfg, js), height=0)


_WATCH_COMPONENT = None


def watch_bridge(m: CardModel) -> None:
    """Listen for heart clicks in the gaps table and add the name."""
    global _WATCH_COMPONENT
    import streamlit.components.v1 as components
    from desk_pages import home_layout as hl
    path = Path(__file__).resolve().parent.parent / "components" / "gap_watch"
    if not (path / "index.html").exists():
        return
    if _WATCH_COMPONENT is None:
        _WATCH_COMPONENT = components.declare_component("tb_gap_watch", path=str(path))
    _WATCH_COMPONENT(key="pog_watch", default=None, on_change=functools.partial(
        hl.take_watch_requests, "pog_watch", {str(r["symbol"]) for r in m.up + m.down},
        "Pre-Open Gaps"))


def table_html(m: CardModel, sparks: dict | None = None,
               watched: frozenset | set = frozenset()) -> str:
    """The whole gaps table as one HTML string: aligned header, tinted group
    divider rows (▲ up / ▼ down / ⓘ ex-date, the last only when non-empty) and
    compact rows. Every company-written string goes through `html_escape`;
    links through `safe_url`. Pure — tested in test_pre_open_gaps.py."""
    sparks = sparks or {}
    rows_all = m.up + m.down
    spark = {r["symbol"]: spark_svg(sparks.get(r["symbol"])) for r in rows_all}
    cols = [c for c in _COLS if c[1] != "spark" or any(spark.values())]
    n = len(cols)
    gmax = max((abs(r["gap"]) for r in rows_all), default=0.0)
    parts = ['<table class="pog"><colgroup>']
    parts += [f'<col style="width:{w}">' if w != "auto" else "<col>" for _, _, w in cols]
    parts.append("</colgroup><thead><tr>")
    parts += [f'<th class="{cls}">{h}</th>' for h, cls, _ in cols]
    parts.append("</tr></thead><tbody>")
    for kind, arrow, label, rows in (("up", "▲", "Gapping up", m.up),
                                     ("down", "▼", "Gapping down", m.down)):
        parts.append(f'<tr class="grp {kind}"><td colspan="{n}">{arrow} {label} · {len(rows)}</td></tr>')
        if rows:
            parts += [_row_html(r, spark, gmax, n == len(_COLS), watched) for r in rows]
        else:
            parts.append(f'<tr class="empty"><td colspan="{n}">None</td></tr>')
    if m.ex_date:
        parts.append(f'<tr class="grp ex"><td colspan="{n}">ⓘ Ex-date · corporate actions · '
                     f'{len(m.ex_date)}</td></tr>')
        for e in m.ex_date:
            parts.append(f'<tr class="row"><td><b>{html_escape(e["symbol"])}</b></td>'
                         f'<td class="extext" colspan="{n - 1}" title="{html_escape(e["text"])}">'
                         f'{html_escape(e["text"])}</td></tr>')
    parts.append("</tbody></table>")
    return "".join(parts)


def render() -> None:
    import streamlit as st
    from zoneinfo import ZoneInfo
    import preopen_store as ps

    with st.container(border=True):
        dates = ps.trade_dates()
        top = st.columns([3, 1.4, 1, 0.5, 0.7], vertical_alignment="center")
        top[0].markdown("##### Pre-Open Gaps")
        if not dates:
            st.info("No auction saved yet — enable **Pre-Open Gaps** in Scheduler Hub "
                    "(runs 10:00 local), or press ↻ after 09:08 IST.")
        day = top[1].selectbox("Session", dates, key="pog_date", label_visibility="collapsed") if dates else None
        fo_only = top[2].toggle("F&O only", key="pog_fo")
        if top[3].button("↻", key="pog_refresh", help="Capture the auction now (NSE pre-open feed)"):
            import preopen_job
            with st.spinner("Reading NSE's pre-open auction…"):
                res = preopen_job.capture_only()
            if res.get("error") and not res.get("written"):
                st.warning(f"Pre-open capture failed: {res['error']}")
            else:
                st.rerun()
        if day is None:
            return
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        note = run_error_note(ps.last_run_for(day))
        if note:
            st.warning(note)
        m = card_model(ps.load_card(day), ps.load_reasons(day), fo_only=fo_only, now_ist=now_ist)
        with top[4].popover("Copy"):
            st.code(card_text(m), language=None)
        kind, text = m.state
        colour = "orange" if kind == "INDICATIVE" else "gray"
        st.caption(f":{colour}[{text}] · {m.subtitle}")
        import watch_rail as _wr
        st.markdown(table_css(), unsafe_allow_html=True)
        from desk_pages import home_layout as _hl
        st.markdown(table_html(m, _wr.read_sparks(), _hl.watched_symbols()), unsafe_allow_html=True)
        if m.up or m.down:
            hover_bridge()
            watch_bridge(m)
        st.caption(f"{m.footer_counts}  \n{FOOTER} {evidence_chip('unmeasured', 'Attention list')}")

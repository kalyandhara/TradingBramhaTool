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

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from urllib.parse import quote

import pandas as pd

from desk_pages import band_title

FINAL_AFTER = time(9, 8)
FOOTER = ("Reasons are filings, corporate actions, deals or sector clusters on record — "
          "a reason on record is not proof of cause. No reason is model-generated. "
          "Attention list, not a signal.")
BADGE = {"T0": ":orange-badge[EX-DATE]", "T1": ":green-badge[FILED · {bucket}]",
         "T1b": ":blue-badge[DEAL]", "T2": ":violet-badge[CLUSTER · {sector}]",
         "NONE": ":gray-badge[NO REASON ON RECORD]"}
_DASH = "—"
_BADGE_TEXT = re.compile(r":\w+-badge\[([^\]]*)\]")
#: Markdown / Streamlit-directive characters. Filing text and corporate-action
#: subjects are written by companies, not by this desk: escaped so a filing cannot
#: inject a link, a fake badge (:green-badge[…]), LaTeX ($…$) or emphasis.
_MD_SPECIAL = re.compile(r"([\\`*_\[\]()#+\-!:<>|~${}])")


def md_escape(text) -> str:
    """Backslash-escape every Markdown/Streamlit-directive character."""
    return _MD_SPECIAL.sub(r"\\\1", str(text or ""))


def safe_url(url) -> str | None:
    """http(s) only, with spaces and parentheses percent-encoded; anything else → None."""
    from urllib.parse import urlsplit
    u = str(url or "").strip()
    if not u or urlsplit(u).scheme.lower() not in ("http", "https"):
        return None
    return quote(u, safe=":/?#&=%.,~@!$'*+;-_")


def _spark_png(closes: list[float] | None) -> str | None:
    """Inline overlay sparkline data URI from stored closes — no live fetch.

    Mirrors dashboard_app.py:4966: a 2.0x0.5 in line chart of the closes,
    latest point as a dot, axes off, transparent PNG data URI. Returns None
    when there are too few points to draw.
    """
    if not closes or len(closes) < 2:
        return None
    import base64, io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(2.0, 0.5), dpi=100)
    ax.plot(closes, color="#2c7fb8", linewidth=1.0)
    ax.scatter([len(closes) - 1], [float(closes[-1])], color="#2c7fb8", s=14,
               zorder=3)
    ax.axis("off")
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, transparent=True, pad_inches=0.02)
    plt.close(fig)
    return ("data:image/png;base64,"
            + base64.b64encode(buf.getvalue()).decode())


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
    out += ["", m.footer_counts, FOOTER]
    return "\n".join(out)


def _rows(st, rows: list[dict], sparks: dict | None = None) -> None:
    if sparks is None:
        import watch_rail as _wr
        sparks = _wr.read_sparks()
    for r in rows:
        c = st.columns([0.5, 1.25, 3.9, 0.72, 0.8, 0.8, 0.8, 0.9],
                       vertical_alignment="center")
        spark_uri = sparks.get(r["symbol"]) if sparks else None
        if spark_uri:
            c[0].image(spark_uri, width=70)
        c[1].markdown(f"**[{md_escape(r['symbol'])}]({r['link']})**")
        reason = r["badge"] + (f" {md_escape(r['text'])}" if r["text"] else "")
        url = safe_url(r["url"])
        if url:
            reason += f" [↗]({url})"
        c[2].markdown(reason)
        c[3].markdown(f":{'green' if r['gap'] > 0 else 'red'}[**{_pct(r['gap'])}**]")
        c[4].caption(r["auction_cr"])
        c[5].caption(r["to_avg_cr"])
        c[6].caption(r["mcap_cr"])
        c[7].caption(r["day"])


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
        sparks = _wr.read_sparks()
        hdr = st.columns([0.5, 1.25, 3.9, 0.72, 0.8, 0.8, 0.8, 0.9])
        for c, h in zip(hdr, ("", "Symbol", "Reason", "Gap", "Auction ₹Cr", "T/O avg ₹Cr", "MCap ₹Cr", "Day")):
            c.caption(f"**{h}**")
        with st.container(border=True):
            band_title(f"Gapping up ({len(m.up)})")
            if m.up:
                _rows(st, m.up, sparks)
            else:
                st.caption("None")
        with st.container(border=True):
            band_title(f"Gapping down ({len(m.down)})")
            if m.down:
                _rows(st, m.down, sparks)
            else:
                st.caption("None")
        with st.container(border=True):
            band_title("Ex-date · corporate actions")
            for e in m.ex_date:
                st.caption(f"ⓘ **{md_escape(e['symbol'])}** — {md_escape(e['text'])}")
        st.caption(f"{m.footer_counts}  \n{FOOTER}")

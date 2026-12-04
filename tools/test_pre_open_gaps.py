"""Tests for desk_pages/pre_open_gaps — the Pre-Open Gaps card's pure parts
(header state, card model, copy text) and its single mount in dashboard_app."""
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desk_pages.pre_open_gaps import FOOTER, card_model, card_text, header_state  # noqa: E402

NOW = datetime(2026, 11, 30, 10, 30)
APP_TEXT = (Path(__file__).parent / "dashboard_app.py").read_text(encoding="utf-8")
NAN = float("nan")


def _r(symbol, gap, *, fo=0, tier=NAN, bucket=NAN, text=NAN, url=NAN, raw=None, ca=0,
       subjects="", held=NAN, filled=NAN, value=2e7, to_avg=3e8, mcap=NAN):
    return dict(symbol=symbol, series="EQ", prev_close=100.0, iep=100 * (1 + (raw if raw is not None else gap) / 100),
                gap_pct=raw if raw is not None else gap, adj_gap_pct=gap, ca_flag=ca, ca_subjects=subjects,
                auction_value=value, mcap=mcap, fo=fo, provisional=0, updated_at="2026-11-30 09:08:16",
                reason_tier=tier, reason_bucket=bucket, reason_text=text, reason_url=url,
                held=held, gap_filled=filled, close=NAN, to_avg=to_avg)


CARD = pd.DataFrame([
    _r("ZETWERK", 6.17, tier="NONE", text="No reason on record"),
    _r("KEC", 5.09, fo=1, tier="T1", bucket="ORDER_WIN", text="Bagging of orders", url="https://x/kec.pdf"),
    _r("HDBFS", -2.09, tier="NONE", text="No reason on record"),
    _r("TECHM", 0.44, raw=-49.78, fo=1, ca=1, subjects="Bonus 1:1"),
    _r("QUIET", 0.3),                                            # not on the card at all
])
REASONS = pd.DataFrame(columns=["symbol", "tier", "text", "is_primary"])
m = card_model(CARD, REASONS, fo_only=False, now_ist=NOW)


def _row(model, sym):
    return next(r for r in model.up + model.down if r["symbol"] == sym)


def test_header_indicative_before_0908():
    assert header_state("2026-11-30", datetime(2026, 11, 30, 9, 5, 41), NOW)[0] == "INDICATIVE"


def test_header_final_same_ist_day():
    s = header_state("2026-11-30", datetime(2026, 11, 30, 9, 8, 16), NOW)
    assert s == ("FINAL", "Auction final · 09:08:16 IST")


def test_header_session_of_on_later_day():
    assert header_state("2026-11-27", datetime(2026, 11, 27, 9, 8, 16), NOW)[1] == "Session of 27-Nov"


def test_rows_sorted_by_abs_gap_and_split_up_down():
    assert [r["symbol"] for r in m.up] == ["ZETWERK", "KEC"]
    assert [r["symbol"] for r in m.down] == ["HDBFS"]


def test_none_reason_shows_explicit_badge():
    assert "NO REASON ON RECORD" in _row(m, "ZETWERK")["badge"]


def test_filed_badge_carries_bucket_and_link():
    k = _row(m, "KEC")
    assert k["badge"] == ":green-badge[FILED · ORDER_WIN]" and k["url"] == "https://x/kec.pdf"
    assert k["link"] == "?nav=analyze&symbol=KEC"


def test_missing_outcome_reads_after_close_not_zero():
    assert _row(m, "KEC")["day"] == "after close"


def test_day_cell_held_and_filled():
    c = CARD.copy()
    c.loc[c.symbol == "KEC", ["held", "gap_filled"]] = [1, 1]
    c.loc[c.symbol == "ZETWERK", ["held", "gap_filled"]] = [0, 1]
    mm = card_model(c, REASONS, fo_only=False, now_ist=NOW)
    assert _row(mm, "KEC")["day"] == "held · filled" and _row(mm, "ZETWERK")["day"] == "faded · filled"


def test_ex_date_artefact_listed_not_ranked():
    assert [r["symbol"] for r in m.ex_date] == ["TECHM"]
    assert "raw −49.8% → adjusted +0.4%" in m.ex_date[0]["text"]
    assert "TECHM" not in [r["symbol"] for r in m.up + m.down]


def test_footer_counts():
    assert m.footer_counts == "3 gaps · 1 filed · 0 deal · 0 cluster · 2 no reason on record"


def test_missing_mcap_and_avg_render_dash_not_zero():
    c = CARD.copy()
    c.loc[c.symbol == "ZETWERK", "to_avg"] = NAN
    z = _row(card_model(c, REASONS, fo_only=False, now_ist=NOW), "ZETWERK")
    assert z["to_avg_cr"] == "—" and z["mcap_cr"] == "—"


def test_card_text_carries_footer_copy():
    t = card_text(m)
    assert FOOTER in t and "No reason is model-generated" in t and "KEC" in t and "+5.1%" in t


def test_fo_only_filters():
    assert {r["symbol"] for r in card_model(CARD, REASONS, fo_only=True, now_ist=NOW).up} == {"KEC"}


def test_empty_card_has_no_rows():
    e = card_model(CARD.iloc[0:0], REASONS, fo_only=False, now_ist=NOW)
    assert e.up == [] and e.down == [] and e.footer_counts.startswith("0 gaps")


def test_md_escape_neutralises_links_badges_and_latex():
    from desk_pages.pre_open_gaps import md_escape
    s = md_escape("Win [click](javascript:alert(1)) :green-badge[FAKE] $x$ **b**")
    assert "[click](" not in s and ":green-badge[" not in s and "$x$" not in s and "**b**" not in s


def test_safe_url_allows_only_http_and_encodes():
    from desk_pages.pre_open_gaps import safe_url
    assert safe_url("javascript:alert(1)") is None
    assert safe_url("data:text/html,x") is None
    assert safe_url("https://nsearchives.nseindia.com/a b).pdf") == "https://nsearchives.nseindia.com/a%20b%29.pdf"
    assert safe_url(None) is None


def test_run_error_note_only_when_the_day_had_an_error():
    from desk_pages.pre_open_gaps import run_error_note
    assert run_error_note(None) is None
    assert run_error_note({"error": None}) is None
    assert "corporate actions" in run_error_note({"error": "corporate actions: 403"})


def test_mounted_once_in_dashboard_app():
    assert APP_TEXT.count("dpages.home_preopen_gaps()") == 1


# ── table_html: the restyled single-table render (2026-12-03) ────────────────
from desk_pages.pre_open_gaps import html_escape, spark_svg, table_html  # noqa: E402


def test_table_has_aligned_header_and_group_dividers():
    h = table_html(m, {})
    assert h.count("<table") == 1 and "<thead>" in h
    assert "▲ Gapping up · 2" in h and "▼ Gapping down · 1" in h
    assert "Auction ₹Cr" in h and "T/O avg ₹Cr" in h


def test_table_keeps_meaning_no_reason_pill_and_filed_pill():
    h = table_html(m, {})
    assert "— none on record" in h and "FILED · ORDER WIN" in h
    assert 'href="https&#58;//x/kec.pdf"' in h and 'target="_blank"' in h
    assert 'href="?nav=analyze&amp;symbol=KEC"' in h


def test_table_ex_date_group_only_when_present():
    assert "Ex-date · corporate actions · 1" in table_html(m, {})
    c = CARD[CARD.symbol != "TECHM"]
    assert "Ex-date" not in table_html(card_model(c, REASONS, fo_only=False, now_ist=NOW), {})


def test_table_empty_groups_render_none_row():
    e = card_model(CARD.iloc[0:0], REASONS, fo_only=False, now_ist=NOW)
    h = table_html(e, {})
    assert h.count('<tr class="empty">') == 2 and "Ex-date" not in h


def test_table_escapes_company_text():
    c = CARD.copy()
    c.loc[c.symbol == "KEC", "reason_text"] = '<script>x</script> :green-badge[FAKE] $x$ "q"'
    h = table_html(card_model(c, REASONS, fo_only=False, now_ist=NOW), {})
    assert "<script>" not in h and ":green-badge[" not in h and "$x$" not in h
    assert "&lt;script&gt;" in h


def test_table_drops_unsafe_url():
    c = CARD.copy()
    c.loc[c.symbol == "KEC", "reason_url"] = "javascript:alert(1)"
    h = table_html(card_model(c, REASONS, fo_only=False, now_ist=NOW), {})
    assert "javascript" not in h and 'class="src"' not in h


def test_spark_only_when_closes_exist():
    assert spark_svg(None) == "" and spark_svg([1.0]) == ""
    assert spark_svg([1.0, 2.0, 1.5]).startswith("<svg")
    h = table_html(m, {"KEC": [1.0, 2.0, 3.0]})
    assert h.count("<svg") == 1


def test_missing_numbers_render_dash_cell():
    assert '<td class="num na">—</td>' in table_html(m, {})


def test_html_escape_neutralises_markup():
    s = html_escape('<b>x</b> [l](u) **e** $m$')
    assert "<b>" not in s and "[l]" not in s and "**" not in s and "$m$" not in s


def test_table_html_carries_no_style_block():
    # The desk's global CSS hides any markdown container holding <style>.
    from desk_pages.pre_open_gaps import table_css
    assert "<style" not in table_html(m, {}) and table_css().startswith("<style>")


def test_spark_column_dropped_when_no_row_has_a_line():
    # No empty gutter: the spark column exists only if some row can draw one.
    h = table_html(m, {})
    assert 'class="spark"' not in h and h.count("<th class") == 7
    h2 = table_html(m, {"KEC": [1.0, 2.0]})
    assert h2.count("<th class") == 8 and h2.count('<td class="spark">') == 3


# ── hover chart overlay (B-180 card for the gaps table) ─────────────────────
def test_symbol_cells_carry_chart_symbol_for_hover():
    h = table_html(m, {})
    assert 'class="symcell"' in h and 'data-chart="KEC.NS"' in h and 'data-gap="+5.1%"' in h


def test_hover_bridge_cannot_be_broken_out_of():
    from desk_pages.pre_open_gaps import hover_bridge_html
    h = hover_bridge_html({"chart_api": "x"}, "a</script><b>")
    assert h.count("</script>") == 1 and h.endswith("</script>")
    assert "tb-gap-hover-js" in h and "__tbGapHoverCfg" in h


def test_hover_script_file_present():
    js = (Path(__file__).parent / "components" / "gap_hover.js").read_text(encoding="utf-8")
    # Delegates on the table's symbol cells, installs once, takes its API from cfg.
    assert "table.pog td.symcell" in js and "__tbGapHoverInstalled" in js
    assert "cfg().chart_api" in js


def test_chart_tool_button_per_row():
    h = table_html(m, {})
    assert h.count('class="chartbtn"') == 3 and 'target="tb_chart_tool"' in h
    assert "localhost&#58;5001/?symbol=KEC.NS&amp;tf=1d" in h

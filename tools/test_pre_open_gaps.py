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

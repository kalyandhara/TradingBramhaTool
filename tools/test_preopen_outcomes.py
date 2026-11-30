"""Tests for preopen_outcomes — day outcome of an auction gap (bhavcopy OHLC) and the
20-session turnover average."""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preopen_outcomes import compute_outcome, turnover_avg  # noqa: E402


def _bhav(o, h, l, c):
    return {"open": o, "high": h, "low": l, "close": c}


def test_gap_up_held_not_filled():
    o = compute_outcome("KEC", 105.0, 100.0, 5.0, _bhav(105, 110, 103, 108))
    assert o.held is True and o.gap_filled is False
    assert o.close_vs_iep_pct == pytest.approx((108 / 105 - 1) * 100)
    assert o.open_vs_iep_pct == pytest.approx(0.0)


def test_gap_up_filled_when_low_hits_adj_prev():
    o = compute_outcome("KEC", 105.0, 100.0, 5.0, _bhav(105, 106, 99.5, 101))
    assert o.gap_filled is True and o.held is True


def test_gap_up_faded_below_prev_close():
    o = compute_outcome("KEC", 105.0, 100.0, 5.0, _bhav(105, 106, 97, 98))
    assert o.held is False and o.gap_filled is True


def test_gap_down_held_sign():
    o = compute_outcome("DN", 95.0, 100.0, -5.0, _bhav(95, 97, 90, 92))
    assert o.held is True and o.gap_filled is False


def test_gap_down_filled_when_high_reaches_prev():
    o = compute_outcome("DN", 95.0, 100.0, -5.0, _bhav(95, 100.5, 94, 99))
    assert o.gap_filled is True


def test_missing_bhav_leaves_outcome_none():
    o = compute_outcome("KEC", 105.0, 100.0, 5.0, None)
    assert o.symbol == "KEC"
    assert all(getattr(o, f) is None for f in ("open", "high", "low", "close", "open_vs_iep_pct",
                                               "close_vs_iep_pct", "gap_filled", "held"))


def test_flat_gap_has_prices_but_no_direction_verdict():
    o = compute_outcome("F", 100.0, 100.0, 0.0, _bhav(100, 101, 99, 100.5))
    assert o.close == 100.5 and o.held is None and o.gap_filled is None


def _hist(sym, n, value=1e7):
    return pd.DataFrame({"trade_date": [f"2026-10-{d:02d}" for d in range(1, n + 1)],
                         "symbol": [sym] * n, "turnover": [value] * n})


def test_turnover_avg_needs_min_sessions():
    assert turnover_avg(_hist("A", 9), ["A"]) == {"A": None}


def test_turnover_avg_is_mean_of_last_n():
    h = pd.concat([_hist("A", 25, 1e7)])
    h.loc[h.index[:5], "turnover"] = 9e9                     # the oldest 5 fall outside 20
    assert turnover_avg(h, ["A"], sessions=20)["A"] == pytest.approx(1e7)


def test_turnover_avg_unknown_symbol_is_none():
    assert turnover_avg(_hist("A", 20), ["ZZ"]) == {"ZZ": None}

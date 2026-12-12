"""Tests for htf_fvg_ltf_mss_study (bead upg) — detectors and the fixed decision rule."""
import math

import numpy as np

import htf_fvg_ltf_mss_study as s


def test_find_gaps_bull_and_bear_with_size_floor():
    dh = np.array([100, 101, 105, 106, 99.0])
    dl = np.array([98, 99, 102, 103, 95.0])
    g = s.find_gaps(dh, dl)
    assert g[0] == {"i": 2, "bull": True, "top": 102.0, "bot": 100.0}
    # bar 4: high 99 < low[2] 102 -> bearish gap [99, 102]
    assert any(x["i"] == 4 and not x["bull"] and x["bot"] == 99 and x["top"] == 102 for x in g)
    # a 0.1% gap is below MIN_GAP_PCT
    assert s.find_gaps(np.array([100, 100.05, 100.2]), np.array([99, 99.5, 100.1])) == []


def test_gap_death_on_close_beyond_far_edge():
    g = {"i": 2, "bull": True, "top": 102.0, "bot": 100.0}
    dc = np.array([0, 0, 103, 101, 99.5, 104])
    assert s.gap_death(g, dc) == 4


def test_mss_uses_only_confirmed_pivots_formed_by_tap():
    # pivot high at bar 3 (h=110); confirmed at 6. Tap at bar 7, break at bar 9.
    h = np.array([100, 101, 105, 110, 104, 103, 102, 101, 104, 112, 111.0])
    l = h - 3
    c = h - 1
    ph, pl = s.pivot_highs(h), s.pivot_lows(l)
    assert ph[3]
    assert s.mss_after_tap(7, True, h, l, c, ph, pl, bot=95, top=99) == 9
    # a close below the gap bottom before the break cancels the watch
    c2 = c.copy()
    c2[8] = 94
    assert s.mss_after_tap(7, True, h, l, c2, ph, pl, bot=95, top=99) is None
    # a watch too short to reach the break
    assert s.mss_after_tap(7, True, h, l, c, ph, pl, bot=95, top=99, watch=1) is None


def test_fwd_return_session_offset_and_cost():
    o = np.array([100, 100, 100, 100.0])
    c = np.array([100, 101, 102, 110.0])
    sess_of_bar = np.array([0, 0, 1, 1])
    sess_last_bar = np.array([1, 3])
    r = s.fwd_return(0, True, o, c, sess_of_bar, sess_last_bar, 1)
    assert math.isclose(r, math.log(1.10) - s.COST)
    assert s.fwd_return(0, True, o, c, sess_of_bar, sess_last_bar, 2) is None
    assert math.isclose(s.fwd_return(0, False, o, c, sess_of_bar, sess_last_bar, 1),
                        -math.log(1.10) - s.COST)


def test_match_b1_same_quarter_no_reuse_no_overlap():
    T = [{"e": 100, "bull": True, "session": "2025-02-01"},
         {"e": 200, "bull": True, "session": "2025-02-10"}]
    B1 = [{"e": 110, "bull": True, "session": "2025-02-02"},   # overlaps
          {"e": 150, "bull": True, "session": "2025-02-05"},
          {"e": 160, "bull": False, "session": "2025-02-05"},  # wrong side
          {"e": 300, "bull": True, "session": "2025-04-05"}]   # wrong quarter
    pairs = s.match_b1(T, B1)
    # T@100 cannot take B1@110 (overlap) -> 150; T@200 then takes 110 (90 bars away)
    assert [(t["e"], b["e"]) for t, b in pairs] == [(100, 150), (200, 110)]


def test_holm_and_decision_rule():
    assert s.holm([0.01, 0.04]) == [True, True]
    assert s.holm([0.03, 0.04]) == [False, False]
    c = {"T_minus_B1": {"mean": 0.01, "p": 0.001}, "T_minus_B2": {"mean": 0.01, "p": 0.01}}
    third = {"T_minus_B1": {"mean": 0.01}, "T_minus_B2": {"mean": 0.01}}
    assert s.decide(c, [third] * 3, 0.002, True)[0] == "NESTING EDGE"
    assert s.decide(c, [third] * 3, -0.002, True)[0] == "NULL"
    assert s.decide(c, [third] * 3, 0.002, False)[0] == "TOO FEW"
    neg = {k: {"mean": -0.01, "p": 0.001} for k in c}
    assert s.decide(neg, [third] * 3, 0.002, True)[0] == "INVERTED"

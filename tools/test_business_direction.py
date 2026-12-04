#!/usr/bin/env python3
"""Tests for business_direction (B-?). No network: every case uses synthetic
payloads, so each case is deterministic."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import business_direction as bd

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


def test_module_imports():
    assert hasattr(bd, "assess")
    assert hasattr(bd, "_curve")
    assert hasattr(bd, "_axis")


def test_placeholder_assess_shape():
    res = bd.assess("TEST.NS")
    assert set(res.keys()) == {"symbol", "axes", "direction_word", "direction_score", "coverage"}
    assert res["symbol"] == "TEST.NS"
    assert res["direction_word"] is None
    assert res["direction_score"] is None
    assert res["coverage"] == {"have": 0, "total": 0, "missing": []}


# --- _curve tests -----------------------------------------------------------
_ANCHORS = bd._ANCHORS


def test_curve_missing_returns_none():
    assert bd._curve(None, _ANCHORS["rev_yoy_gap"], False) is None


def test_curve_nan_returns_none():
    assert bd._curve(float("nan"), _ANCHORS["rev_yoy_gap"], False) is None


def test_curve_clamps_outside_anchors():
    anchors = _ANCHORS["rev_yoy_gap"]  # ascending: 20→95
    assert bd._curve(-999, anchors, False) == 10   # below floor → 10
    assert bd._curve(999, anchors, False) == 100   # above ceiling → 100


def test_curve_descending_clamps():
    anchors = _ANCHORS["margin_cv"]  # lower_is_better=True, descending 95→20
    assert bd._curve(0.01, anchors, True) == 100   # below floor → 100 (best)
    assert bd._curve(9.0, anchors, True) == 10     # above ceiling → 10 (worst)


def test_curve_interpolates():
    anchors = _ANCHORS["rev_yoy_gap"]
    # 5 is the middle anchor -> score 55 exactly
    assert bd._curve(5, anchors, False) == 55
    # 10 is halfway between 5 (55) and 15 (80)
    assert bd._curve(10, anchors, False) == 68


# --- _axis tests ------------------------------------------------------------
def test_axis_all_missing_returns_none():
    res = bd._axis("x", "X", [("a", None, ""), ("b", None, "")])
    assert res["score"] is None
    assert res["verdict"] is None
    assert res["missing"] == ["a", "b"]
    assert res["n_used"] == 0
    assert res["n_possible"] == 2


def test_axis_mean_agg():
    res = bd._axis("x", "X", [("a", 80, "d1"), ("b", 40, "d2")])
    assert res["score"] == 60
    assert res["verdict"] == "MODERATE"
    assert res["n_used"] == 2
    assert res["drivers"] == "d1, d2"


def test_axis_min_drag():
    res = bd._axis("x", "X", [("a", 90, "d1"), ("b", 20, "d2")], agg="min_drag")
    # mean=55, worst=20, 50/50 -> 38
    assert res["score"] == 38
    assert res["verdict"] == "WEAK"


# --- trajectory axis tests --------------------------------------------------
def _deep_trajectory(*, revenue_yoy=None, profit_yoy=None,
                     revenue_cagr_3y=None, profit_cagr_3y=None,
                     margin_cv=None, annual_margins=None):
    deep = {}
    if revenue_yoy is not None:
        deep["revenue_yoy"] = revenue_yoy
    if profit_yoy is not None:
        deep["profit_yoy"] = profit_yoy
    if revenue_cagr_3y is not None:
        deep["revenue_cagr_3y"] = revenue_cagr_3y
    if profit_cagr_3y is not None:
        deep["profit_cagr_3y"] = profit_cagr_3y
    if margin_cv is not None:
        deep["margin_cv"] = margin_cv
    if annual_margins is not None:
        deep["annual"] = [{"net_margin": m} for m in annual_margins]
    return deep


def test_trajectory_improving():
    deep = _deep_trajectory(
        revenue_yoy=30, revenue_cagr_3y=10,      # gap +20 → 95
        profit_yoy=30, profit_cagr_3y=10,        # gap +20 → 95
        margin_cv=0.05,                          # → 95
    )
    res = bd._score_trajectory({}, deep)
    assert res["score"] >= 70, res
    assert res["verdict"] == "STRONG"
    assert res["missing"] == []
    assert res["n_used"] == 3


def test_trajectory_deteriorating():
    deep = _deep_trajectory(
        revenue_yoy=-10, revenue_cagr_3y=20,     # gap -30 → 20
        profit_yoy=-10, profit_cagr_3y=20,       # gap -30 → 20
        margin_cv=0.9,                           # → 10
    )
    res = bd._score_trajectory({}, deep)
    assert res["score"] <= 30, res
    assert res["verdict"] == "POOR"


def test_trajectory_partial_missing_still_scores():
    deep = _deep_trajectory(
        revenue_yoy=5,
        profit_yoy=5, profit_cagr_3y=10,
        margin_cv=0.10,
    )
    res = bd._score_trajectory({}, deep)
    assert res["score"] is not None
    assert res["n_used"] == 2


def test_trajectory_all_missing():
    deep = _deep_trajectory()
    res = bd._score_trajectory({}, deep)
    assert res["score"] is None
    assert res["verdict"] is None
    assert res["n_used"] == 0


# --- valuation vs history axis tests ----------------------------------------
def _make_closes(points: dict[str, float]):
    """points: {period_iso: close_price} → pandas Series indexed by date."""
    import pandas as pd
    dates = pd.to_datetime(list(points.keys()))
    return pd.Series(list(points.values()), index=dates)


def test_valuation_discount_vs_own_history():
    annual = [
        {"period": "2023-03-31", "eps": 10.0},
        {"period": "2024-03-31", "eps": 12.0},
        {"period": "2025-03-31", "eps": 15.0},
    ]
    # P/E at year-ends: 150/10=15, 240/12=20, 375/15=25 → median 20
    closes = _make_closes({"2023-03-31": 150.0, "2024-03-31": 240.0, "2025-03-31": 375.0})
    # current P/E 16 → -20% vs median → high score
    res = bd._score_valuation_vs_history({"pe": 16.0}, {"annual": annual}, closes=closes)
    assert res["score"] >= 70, res
    assert res["verdict"] == "STRONG"
    assert res["missing"] == []


def test_valuation_premium_vs_own_history():
    annual = [
        {"period": "2023-03-31", "eps": 10.0},
        {"period": "2024-03-31", "eps": 12.0},
        {"period": "2025-03-31", "eps": 15.0},
    ]
    closes = _make_closes({"2023-03-31": 150.0, "2024-03-31": 240.0, "2025-03-31": 375.0})
    # current P/E 30 → +50% vs median → low score
    res = bd._score_valuation_vs_history({"pe": 30.0}, {"annual": annual}, closes=closes)
    assert res["score"] <= 30, res
    assert res["verdict"] == "POOR"


def test_valuation_no_closes_is_missing():
    annual = [{"period": "2023-03-31", "eps": 10.0}]
    res = bd._score_valuation_vs_history({"pe": 16.0}, {"annual": annual}, closes=None)
    assert res["score"] is None
    assert res["verdict"] is None


def test_valuation_fewer_than_two_priced_year_ends_is_missing():
    # Only one year-end priceable → fewer than 2 → missing
    annual = [{"period": "2023-03-31", "eps": 10.0}]
    closes = _make_closes({"2023-03-31": 150.0})
    res = bd._score_valuation_vs_history({"pe": 16.0}, {"annual": annual}, closes=closes)
    assert res["score"] is None
    assert res["verdict"] is None


def test_valuation_no_pe_in_fundamentals():
    annual = [{"period": "2023-03-31", "eps": 10.0}, {"period": "2024-03-31", "eps": 12.0}]
    closes = _make_closes({"2023-03-31": 150.0, "2024-03-31": 240.0})
    res = bd._score_valuation_vs_history({}, {"annual": annual}, closes=closes)
    assert res["score"] is None
    assert res["verdict"] is None


# --- earnings quality axis tests --------------------------------------------
def test_earnings_quality_high():
    deep = {
        "annual": [{"net_income": 100.0}],
        "fcf": 120.0,              # FCF > profit → positive gap → high
        "fcf_negative_streak": 0,  # → 100
        "debtor_days": 30,
        "debtor_days_history": [40],  # falling → negative change → high
    }
    res = bd._score_earnings_quality({"dividend_yield": 0.02, "price": 500.0, "eps_ttm": 20.0}, deep)
    assert res["score"] >= 70, res
    assert res["verdict"] == "STRONG"


def test_earnings_quality_low():
    deep = {
        "annual": [{"net_income": 100.0}],
        "fcf": 50.0,               # FCF << profit → negative gap → low
        "fcf_negative_streak": 3,  # → 20
        "debtor_days": 60,
        "debtor_days_history": [40],  # rising → positive change → low
    }
    res = bd._score_earnings_quality({"dividend_yield": 0.0, "price": 500.0, "eps_ttm": 20.0}, deep)
    assert res["score"] <= 35, res


def test_earnings_quality_min_drag_not_compensable():
    # Great FCF gap but long FCF negative streak → min_drag drags score down
    deep = {
        "annual": [{"net_income": 100.0}],
        "fcf": 200.0,              # huge positive gap → ~95
        "fcf_negative_streak": 2,  # → 50
    }
    res = bd._score_earnings_quality({}, deep)
    # mean ~72, worst 50 → min_drag ~61 → below STRONG threshold
    assert res["score"] < 70, res


def test_earnings_quality_partial_missing():
    deep = {
        "annual": [{"net_income": 100.0}],
        "fcf": 120.0,
        # streak missing, debtor days missing, no dividend info
    }
    res = bd._score_earnings_quality({}, deep)
    assert res["score"] is not None
    assert res["n_used"] == 1  # only fcf_profit_gap_pct resolved


def test_earnings_quality_all_missing():
    res = bd._score_earnings_quality({}, {"annual": [{"net_income": None}]})
    assert res["score"] is None
    assert res["verdict"] is None


def test_earnings_quality_divide_by_zero_guard():
    # net_income = 0 → fcf_profit_gap_pct skipped (division by zero guarded)
    deep = {"annual": [{"net_income": 0.0}], "fcf": 100.0}
    res = bd._score_earnings_quality({}, deep)
    # No FCF gap sub-score (profit=0), no other inputs → score None
    assert res["score"] is None


# --- capital allocation axis tests ------------------------------------------
def test_capital_allocation_high():
    deep = {
        "roce": 18.0,
        "roce_prev": 14.0,       # +4pp → ~88
        "capex": 40.0,
        "depreciation": 100.0,   # reinvestment 40% → ~65
    }
    res = bd._score_capital_allocation({}, deep)
    assert res["score"] >= 70, res


def test_capital_allocation_low():
    deep = {
        "roce": 8.0,
        "roce_prev": 15.0,        # -7pp → low
        "capex": 200.0,
        "depreciation": 100.0,    # reinvestment 200% → empire-building → low
    }
    res = bd._score_capital_allocation({}, deep)
    assert res["score"] <= 35, res


def test_capital_allocation_depreciation_zero_guard():
    deep = {"roce": 18.0, "roce_prev": 15.0, "capex": 60.0, "depreciation": 0.0}
    res = bd._score_capital_allocation({}, deep)
    # reinvestment sub-score skipped (depreciation=0), ROCE trend still counts
    assert res["score"] is not None
    assert res["n_used"] == 1


def test_capital_allocation_all_missing():
    res = bd._score_capital_allocation({}, {})
    assert res["score"] is None
    assert res["verdict"] is None
    assert res["n_used"] == 0


# --- assess() combined + coverage + direction word tests --------------------
def _full_payload(direction: str = "improving"):
    """Synthetic payload producing all four axes at a given quality level."""
    if direction == "improving":
        deep = {
            "annual": [{"net_income": 100.0, "net_margin": 0.20}],
            "revenue_yoy": 25.0, "revenue_cagr_3y": 10.0,
            "profit_yoy": 25.0, "profit_cagr_3y": 10.0,
            "margin_cv": 0.05,
            "fcf": 120.0, "fcf_negative_streak": 0,
            "debtor_days": 30, "debtor_days_history": [40],
            "roce": 18.0, "roce_prev": 14.0,
        }
        fundamentals = {"pe": 16.0, "dividend_yield": 0.02, "price": 500.0, "eps_ttm": 20.0}
    elif direction == "deteriorating":
        deep = {
            "annual": [{"net_income": 100.0, "net_margin": 0.05}],
            "revenue_yoy": -10.0, "revenue_cagr_3y": 20.0,
            "profit_yoy": -10.0, "profit_cagr_3y": 20.0,
            "margin_cv": 0.9,
            "fcf": 50.0, "fcf_negative_streak": 3,
            "debtor_days": 60, "debtor_days_history": [40],
            "roce": 8.0, "roce_prev": 15.0,
        }
        fundamentals = {"pe": 30.0}
    else:  # mixed
        deep = {
            "annual": [{"net_income": 100.0, "net_margin": 0.15}],
            "revenue_yoy": 25.0, "revenue_cagr_3y": 10.0,
            "profit_yoy": -10.0, "profit_cagr_3y": 20.0,
            "margin_cv": 0.05,
            "fcf": 120.0, "fcf_negative_streak": 0,
            "debtor_days": 30, "debtor_days_history": [40],
            "roce": 8.0, "roce_prev": 15.0,
        }
        fundamentals = {"pe": 16.0}
    return fundamentals, deep


def test_assess_improving():
    f, d = _full_payload("improving")
    res = bd.assess("TEST.NS", f, d)
    assert res["direction_word"] == "IMPROVING", res
    assert res["direction_score"] >= 70, res
    assert res["coverage"]["have"] > 0


def test_assess_deteriorating():
    f, d = _full_payload("deteriorating")
    res = bd.assess("TEST.NS", f, d)
    assert res["direction_word"] == "DETERIORATING", res
    assert res["direction_score"] <= 50, res


def test_assess_mixed_stable():
    f, d = _full_payload("mixed")
    res = bd.assess("TEST.NS", f, d)
    assert res["direction_word"] == "STABLE", res


def test_assess_deep_none():
    res = bd.assess("TEST.NS")
    assert res["direction_word"] is None
    assert res["direction_score"] is None
    assert res["coverage"]["have"] == 0
    assert res["coverage"]["total"] == 0


def test_assess_cut_points():
    # direction_score exactly 70 → IMPROVING; 50 → STABLE; 49 → DETERIORATING
    assert bd._direction_word(70) == "IMPROVING"
    assert bd._direction_word(50) == "STABLE"
    assert bd._direction_word(49) == "DETERIORATING"
    assert bd._direction_word(None) is None


# --- CLI entry tests --------------------------------------------------------
def test_cli_help_exits_zero():
    try:
        bd.main(["--help"])
    except SystemExit as e:
        assert e.code == 0, f"expected exit 0, got {e.code}"
        return
    raise AssertionError("main(['--help']) did not raise SystemExit")


def test_cli_no_symbols_returns_one():
    assert bd.main([]) == 1


if __name__ == "__main__":
    test_module_imports()
    check("module imports", True)
    test_placeholder_assess_shape()
    check("assess returns shaped empty dict", True)
    test_curve_missing_returns_none()
    check("_curve missing -> None", True)
    test_curve_nan_returns_none()
    check("_curve NaN -> None", True)
    test_curve_clamps_outside_anchors()
    check("_curve clamps outside anchors", True)
    test_curve_descending_clamps()
    check("_curve descending clamps", True)
    test_curve_interpolates()
    check("_curve interpolates", True)
    test_axis_all_missing_returns_none()
    check("_axis all missing -> None", True)
    test_axis_mean_agg()
    check("_axis mean agg", True)
    test_axis_min_drag()
    check("_axis min_drag", True)
    test_trajectory_improving()
    check("trajectory improving", True)
    test_trajectory_deteriorating()
    check("trajectory deteriorating", True)
    test_trajectory_partial_missing_still_scores()
    check("trajectory partial missing still scores", True)
    test_trajectory_all_missing()
    check("trajectory all missing", True)
    test_valuation_discount_vs_own_history()
    check("valuation discount vs own history", True)
    test_valuation_premium_vs_own_history()
    check("valuation premium vs own history", True)
    test_valuation_no_closes_is_missing()
    check("valuation no closes missing", True)
    test_valuation_fewer_than_two_priced_year_ends_is_missing()
    check("valuation fewer than two year-ends missing", True)
    test_valuation_no_pe_in_fundamentals()
    check("valuation no PE missing", True)
    test_earnings_quality_high()
    check("earnings quality high", True)
    test_earnings_quality_low()
    check("earnings quality low", True)
    test_earnings_quality_min_drag_not_compensable()
    check("earnings quality min_drag", True)
    test_earnings_quality_partial_missing()
    check("earnings quality partial missing", True)
    test_earnings_quality_all_missing()
    check("earnings quality all missing", True)
    test_earnings_quality_divide_by_zero_guard()
    check("earnings quality divide-by-zero guard", True)
    test_capital_allocation_high()
    check("capital allocation high", True)
    test_capital_allocation_low()
    check("capital allocation low", True)
    test_capital_allocation_depreciation_zero_guard()
    check("capital allocation depreciation zero guard", True)
    test_capital_allocation_all_missing()
    check("capital allocation all missing", True)
    test_assess_improving()
    check("assess improving", True)
    test_assess_deteriorating()
    check("assess deteriorating", True)
    test_assess_mixed_stable()
    check("assess mixed stable", True)
    test_assess_deep_none()
    check("assess deep none", True)
    test_assess_cut_points()
    check("assess cut points", True)
    test_cli_help_exits_zero()
    check("cli help exits zero", True)
    test_cli_no_symbols_returns_one()
    check("cli no symbols returns one", True)
    if FAILURES:
        print(f"\n{len(FAILURES)} failure(s):")
        for f in FAILURES:
            print("  ", f)
        sys.exit(1)
    print("\nAll placeholder tests passed.")

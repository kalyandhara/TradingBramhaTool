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
    if FAILURES:
        print(f"\n{len(FAILURES)} failure(s):")
        for f in FAILURES:
            print("  ", f)
        sys.exit(1)
    print("\nAll placeholder tests passed.")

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


if __name__ == "__main__":
    test_module_imports()
    check("module imports", True)
    test_placeholder_assess_shape()
    check("assess returns shaped empty dict", True)
    if FAILURES:
        print(f"\n{len(FAILURES)} failure(s):")
        for f in FAILURES:
            print("  ", f)
        sys.exit(1)
    print("\nAll placeholder tests passed.")

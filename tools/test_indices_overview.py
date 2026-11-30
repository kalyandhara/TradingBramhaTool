#!/usr/bin/env python3
"""Tests for indices_overview page logic — no network.

Covers the pure sort-key ordering and the integration with
`index_returns.compute_index_returns` using synthetic close-file frames.
Follows the desk convention: check-based runner, coverage-honest,
missing -> None never 0, stdlib only.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "desk_pages"))

import pandas as pd

import index_returns as ir


FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


def _row(name: str, dates, closes) -> pd.DataFrame:
    return pd.DataFrame({"Index Date": dates,
                         "Closing Index Value": closes})


def test_sort_key_name_ascending_none_last():
    """`_sort_key('name')` sorts names ascending, None last."""
    import indices_overview as io
    key = io._sort_key("name")
    results = [
        {"name": "Nifty Metal",   "ret_3m": 5.0},
        {"name": "Nifty Bank",    "ret_3m": None},
        {"name": None,            "ret_3m": 1.0},
        {"name": "Nifty Auto",    "ret_3m": -2.0},
    ]
    ordered = sorted(results, key=key)
    names = [r["name"] for r in ordered]
    check("names ascending", names == ["Nifty Auto", "Nifty Bank", "Nifty Metal", None],
          f"got {names}")


def test_sort_key_ret_descending_none_last():
    """`_sort_key('ret_3m')` sorts descending, None last."""
    import indices_overview as io
    key = io._sort_key("ret_3m")
    results = [
        {"name": "A", "ret_3m": 1.0},
        {"name": "B", "ret_3m": 5.0},
        {"name": "C", "ret_3m": None},
        {"name": "D", "ret_3m": -3.0},
    ]
    ordered = sorted(results, key=key)
    names = [r["name"] for r in ordered]
    check("descending by ret_3m", names == ["B", "A", "D", "C"], f"got {names}")
    check("None last", ordered[-1]["name"] == "C")


def test_sort_key_drawdown_descending_none_last():
    import indices_overview as io
    key = io._sort_key("drawdown_pct")
    results = [
        {"name": "A", "drawdown_pct": -10.0},
        {"name": "B", "drawdown_pct": None},
        {"name": "C", "drawdown_pct": -2.0},
    ]
    ordered = sorted(results, key=key)
    check("least drawdown first", ordered[0]["name"] == "C")
    check("None last", ordered[-1]["name"] == "B")


def test_compute_index_returns_integration():
    """Synthetic frames -> results for every symbol, coverage honest."""
    frames = {
        "Nifty 50": _row("Nifty 50", ["27-08-2026", "27-11-2026"], [24000.0, 25607.20]),
        "Nifty 500": _row("Nifty 500", ["27-08-2026", "27-11-2026"], [22000.0, 23949.35]),
        "Nifty Bank": _row("Nifty Bank", ["27-08-2026", "27-11-2026"], [50000.0, 63040.90]),
    }
    universe = [
        {"symbol": "NIFTY50", "name": "Nifty 50", "category": "Broad", "status": "Ready"},
        {"symbol": "NIFTY500", "name": "Nifty 500", "category": "Broad", "status": "Ready"},
        {"symbol": "NIFTYBANK", "name": "Nifty Bank", "category": "Sector", "status": "Ready"},
        {"symbol": "NIFTYAUTO", "name": "Nifty Auto", "category": "Sector", "status": "Partial"},
    ]
    out = ir.compute_index_returns(universe, frames)
    names = {r["symbol"] for r in out}
    check("all symbols present", names == {"NIFTY50", "NIFTY500", "NIFTYBANK", "NIFTYAUTO"})
    n500 = next(r for r in out if r["symbol"] == "NIFTY500")
    check("benchmark excess_3m is 0 (index minus itself)", n500["excess_3m"] == 0.0,
          f"got {n500['excess_3m']}")
    auto = next(r for r in out if r["symbol"] == "NIFTYAUTO")
    check("missing index -> ret_3m None", auto["ret_3m"] is None)
    check("missing index coverage 0/5", auto["coverage"]["have"] == 0 and auto["coverage"]["total"] == 5)


if __name__ == "__main__":
    test_sort_key_name_ascending_none_last()
    test_sort_key_ret_descending_none_last()
    test_sort_key_drawdown_descending_none_last()
    test_compute_index_returns_integration()
    total = 9
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES (of {total} checks):")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print(f"\nAll {total} checks passed.")

#!/usr/bin/env python3
"""Tests for index_returns (Task 1 of the indices-overview backlog).
No network: every case uses synthetic close-file payloads, so each case is
deterministic. Follows the desk convention: check-based runner, coverage-honest,
missing -> None never 0, stdlib only.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import index_returns as ir

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


# ── synthetic close-file frames (NSE columns) ──────────────────────────────────

def _frame(rows: list[dict]):
    import pandas as pd
    return pd.DataFrame(rows)


def _row(name: str, date: str, close: str, change: str,
         pe="", pb="", dy="") -> dict:
    return {
        "Index Name": name,
        "Index Date": date,
        "Open Index Value": "",
        "High Index Value": "",
        "Low Index Value": "",
        "Closing Index Value": close,
        "Points Change": "",
        "Change(%)": change,
        "Volume": "",
        "Turnover (Rs. Cr.)": "",
        "P/E": pe,
        "P/B": pb,
        "Div Yield": dy,
    }


_NSEI_3M = [
    _row("Nifty 50", "27-08-2026", "24000.00", "-0.50"),   # 3M ago base
    _row("Nifty 50", "27-11-2026", "25607.20", "-1.07"),   # latest
]
_NIFTY500_3M = [
    _row("Nifty 500", "27-08-2026", "22000.00", "-0.30"),
    _row("Nifty 500", "27-11-2026", "23949.35", "-0.57"),
]
_BANKNIFTY_3M = [
    _row("Nifty Bank", "27-08-2026", "50000.00", "-0.20"),
    _row("Nifty Bank", "27-11-2026", "63040.90", "-0.78"),
]

# universe with category + status
UNIVERSE = [
    {"symbol": "NIFTY50", "name": "Nifty 50", "category": "Broad", "status": "Ready"},
    {"symbol": "NIFTY500", "name": "Nifty 500", "category": "Broad", "status": "Ready"},
    {"symbol": "NIFTYBANK", "name": "Nifty Bank", "category": "Sector", "status": "Ready"},
    {"symbol": "NIFTYAUTO", "name": "Nifty Auto", "category": "Sector", "status": "Partial"},
]


def test_module_imports():
    assert hasattr(ir, "compute_index_returns")
    assert hasattr(ir, "excess_vs_benchmark")
    assert hasattr(ir, "trend_label")
    assert hasattr(ir, "drawdown_pct")
    assert hasattr(ir, "vol_20d")


def test_excess_vs_benchmark():
    # Nifty 50: 24000 -> 25607.20 = +6.697%; Nifty 500: 22000 -> 23949.35 = +8.861%
    # excess = 6.697 - 8.861 = -2.16 pp
    ex = ir.excess_vs_benchmark(6.697, 8.861)
    check("excess sign negative", ex < 0, f"got {ex}")
    check("excess magnitude", abs(ex - (-2.164)) < 0.01, f"got {ex}")


def test_excess_missing_benchmark_returns_none():
    assert ir.excess_vs_benchmark(6.697, None) is None
    assert ir.excess_vs_benchmark(None, 8.861) is None


def test_trend_label():
    check("uptrend", ir.trend_label(10.0) == "Uptrend", f"got {ir.trend_label(10.0)}")
    check("downtrend", ir.trend_label(-10.0) == "Downtrend", f"got {ir.trend_label(-10.0)}")
    check("mixed", ir.trend_label(0.0) == "Mixed", f"got {ir.trend_label(0.0)}")
    check("missing -> None", ir.trend_label(None) is None)


def test_drawdown_pct():
    closes = [100.0, 110.0, 90.0, 105.0, 80.0, 95.0]
    dd = ir.drawdown_pct(closes)
    # peak 110, trough 80 -> drawdown = (80-110)/110 = -27.27%
    check("drawdown value", abs(dd - (-27.27)) < 0.01, f"got {dd}")


def test_drawdown_missing():
    assert ir.drawdown_pct([]) is None
    assert ir.drawdown_pct([50.0]) is None   # single point, no drawdown


def test_vol_20d():
    check("zero vol", ir.vol_20d([100.0] * 21) == 0.0,
          f"got {ir.vol_20d([100.0]*21)}")
    check("too few bars -> None", ir.vol_20d([100.0] * 5) is None)


def test_compute_index_returns_basic():
    frames = {
        "Nifty 50": _frame(_NSEI_3M),
        "Nifty 500": _frame(_NIFTY500_3M),
        "Nifty Bank": _frame(_BANKNIFTY_3M),
    }
    out = ir.compute_index_returns(UNIVERSE, frames)
    names = {r["symbol"] for r in out}
    check("all symbols present", names == {"NIFTY50", "NIFTY500", "NIFTYBANK", "NIFTYAUTO"})
    n50 = next(r for r in out if r["symbol"] == "NIFTY50")
    check("Nifty 50 has ret_3m", n50["ret_3m"] is not None, f"got {n50['ret_3m']}")
    check("Nifty 50 excess_3m present", n50["excess_3m"] is not None)
    check("Nifty Auto missing returns -> None", out[-1]["ret_3m"] is None)
    check("coverage present", "coverage" in out[0])
    check("coverage shape", set(out[0]["coverage"].keys()) == {"have", "total", "missing"})


def test_compute_index_returns_excess_vs_nifty500():
    frames = {
        "Nifty 50": _frame(_NSEI_3M),
        "Nifty 500": _frame(_NIFTY500_3M),
        "Nifty Bank": _frame(_BANKNIFTY_3M),
    }
    out = ir.compute_index_returns(UNIVERSE, frames)
    bank = next(r for r in out if r["symbol"] == "NIFTYBANK")
    # Bank: 50000 -> 63040.90 = +26.08%; Nifty500: 22000 -> 23949.35 = +8.86%
    # excess = +17.22 pp -> strongly positive
    check("bank excess positive", bank["excess_3m"] is not None and bank["excess_3m"] > 10,
          f"got {bank['excess_3m']}")


def test_coverage_counts_missing_inputs():
    frames = {
        "Nifty 50": _frame(_NSEI_3M),
        # Nifty 500 missing entirely
        "Nifty Bank": _frame(_BANKNIFTY_3M),
    }
    out = ir.compute_index_returns(UNIVERSE, frames)
    n500 = next(r for r in out if r["symbol"] == "NIFTY500")
    check("Nifty 500 coverage missing ret_3m", "ret_3m" in n500["coverage"]["missing"])
    check("Nifty 500 score None", n500["ret_3m"] is None)


if __name__ == "__main__":
    test_module_imports()
    test_excess_vs_benchmark()
    test_excess_missing_benchmark_returns_none()
    test_trend_label()
    test_drawdown_pct()
    test_drawdown_missing()
    test_vol_20d()
    test_compute_index_returns_basic()
    test_compute_index_returns_excess_vs_nifty500()
    test_coverage_counts_missing_inputs()
    total = 11
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES (of {total} checks):")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print(f"\nAll {total} checks passed.")

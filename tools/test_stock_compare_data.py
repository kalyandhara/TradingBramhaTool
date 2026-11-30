#!/usr/bin/env python3
"""Tests for stock_compare_data — no network, pure sqlite reads against rec_audit.db.

Follows the desk convention: check-based runner, missing -> [] never None guesses.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stock_compare_data as scd

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


def test_unknown_symbol_returns_empty():
    rows = scd.fetch_daily_bars("NO_SUCH_SYMBOL.NS", days=400)
    check("unknown symbol -> []", rows == [], f"got {rows!r}")


def test_known_symbol_returns_rows_oldest_first():
    rows = scd.fetch_daily_bars("RELIANCE.NS", days=400)
    check("known symbol returns rows", isinstance(rows, list) and len(rows) > 0)
    if rows:
        keys = {"date", "open", "high", "low", "close", "volume"}
        check("row keys correct", set(rows[0].keys()) == keys, f"got {set(rows[0].keys())}")
        dates = [r["date"] for r in rows]
        check("oldest first", dates == sorted(dates))


def test_latest_close_known():
    rows = scd.fetch_daily_bars("RELIANCE.NS", days=400)
    close = scd.latest_close(rows)
    check("latest_close is a float", isinstance(close, float))
    check("latest_close matches last row", abs(close - rows[-1]["close"]) < 1e-6)


def test_latest_close_empty():
    check("empty -> None", scd.latest_close([]) is None)


def test_days_limit_respected():
    rows = scd.fetch_daily_bars("RELIANCE.NS", days=5)
    check("at most 5 rows", len(rows) <= 5)


if __name__ == "__main__":
    test_unknown_symbol_returns_empty()
    test_known_symbol_returns_rows_oldest_first()
    test_latest_close_known()
    test_latest_close_empty()
    test_days_limit_respected()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES:")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print(f"\nAll {5} checks passed.")

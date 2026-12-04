#!/usr/bin/env python3
"""Tests for stock_compare_metrics — pure, no network, synthetic frames.

Each helper: fires / does not fire / too-few-bars -> None.
Follows the desk convention: check-based runner, missing -> None never guessed.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stock_compare_metrics as scm

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


def _rows(closes: list[float], volumes: list[float] | None = None,
          highs: list[float] | None = None, lows: list[float] | None = None,
          opens: list[float] | None = None) -> list[dict]:
    n = len(closes)
    if volumes is None:
        volumes = [1000.0] * n
    if highs is None:
        highs = [c + 1.0 for c in closes]
    if lows is None:
        lows = [c - 1.0 for c in closes]
    if opens is None:
        opens = list(closes)
    return [{"date": f"2026-{i:02d}-01", "open": opens[i], "high": highs[i],
             "low": lows[i], "close": closes[i], "volume": volumes[i]}
            for i in range(n)]


def test_price_known():
    rows = _rows([100.0, 110.0])
    check("price = last close", scm.price(rows) == 110.0)


def test_price_empty():
    check("empty -> None", scm.price([]) is None)


def test_change_pct_positive():
    rows = _rows([100.0, 110.0])
    check("1-session change +10%", abs(scm.change_pct(rows, 1) - 10.0) < 1e-6)


def test_change_pct_negative():
    rows = _rows([100.0, 90.0])
    check("1-session change -10%", abs(scm.change_pct(rows, 1) - (-10.0)) < 1e-6)


def test_change_pct_not_enough_bars():
    rows = _rows([100.0])
    check("1 bar, need 2 -> None", scm.change_pct(rows, 1) is None)


def test_distance_from_52w_high_enough():
    # close now below the max over 252 bars -> negative distance
    closes = [100.0] * 250 + [120.0, 100.0]
    rows = _rows(closes)
    d = scm.distance_from_52w_high_pct(rows)
    check("distance from 52w high negative", d is not None and d < 0,
          f"got {d}")


def test_distance_from_52w_high_not_enough_bars():
    rows = _rows([100.0] * 100)
    check("< 252 bars -> None", scm.distance_from_52w_high_pct(rows) is None)


def test_rsi_14_flat_is_zero():
    rows = _rows([100.0] * 20)
    check("flat rsi = 50 neutral", scm.rsi_14(rows) is not None and abs(scm.rsi_14(rows) - 50.0) < 1e-6,
          f"got {scm.rsi_14(rows)}")


def test_rsi_14_not_enough_bars():
    check("< 15 bars -> None", scm.rsi_14(_rows([100.0] * 14)) is None)


def test_adx_14_flat_is_zero():
    rows = _rows([100.0] * 40, highs=[101.0] * 40, lows=[99.0] * 40)
    a = scm.adx_14(rows)
    check("flat adx = 0", a is not None and abs(a) < 1e-6, f"got {a}")


def test_adx_14_not_enough_bars():
    check("< 30 bars -> None", scm.adx_14(_rows([100.0] * 20)) is None)


def test_volume_vs_avg_spike():
    rows = _rows([100.0] * 21, volumes=[100.0] * 20 + [300.0])
    v = scm.volume_vs_avg(rows)
    check("volume vs avg = 3x", v is not None and abs(v - 3.0) < 1e-6, f"got {v}")


def test_volume_vs_avg_not_enough_bars():
    check("< 21 bars -> None", scm.volume_vs_avg(_rows([100.0] * 5)) is None)


def test_avg_daily_value_cr():
    rows = _rows([100.0] * 5, volumes=[100000.0] * 5)
    # mean(close*volume)=100*100000=1e7 -> /1e7 = 1 crore
    v = scm.avg_daily_value_cr(rows)
    check("avg daily value = 1 cr", abs(v - 1.0) < 1e-6, f"got {v}")


def test_avg_daily_value_empty():
    check("empty -> None", scm.avg_daily_value_cr([]) is None)


if __name__ == "__main__":
    test_price_known()
    test_price_empty()
    test_change_pct_positive()
    test_change_pct_negative()
    test_change_pct_not_enough_bars()
    test_distance_from_52w_high_enough()
    test_distance_from_52w_high_not_enough_bars()
    test_rsi_14_flat_is_zero()
    test_rsi_14_not_enough_bars()
    test_adx_14_flat_is_zero()
    test_adx_14_not_enough_bars()
    test_volume_vs_avg_spike()
    test_volume_vs_avg_not_enough_bars()
    test_avg_daily_value_cr()
    test_avg_daily_value_empty()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES:")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print(f"\nAll {15} checks passed.")

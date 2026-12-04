#!/usr/bin/env python3
"""
index_returns.py — Task 1 of the indices-overview backlog.

Per-index multi-period returns, excess return vs Nifty 500, trend, drawdown and
20D volatility, computed from NSE's all-indices close files
(`nsearchives.nseindia.com/content/indices/ind_close_all_YYYYMMDD.csv` — the same
feed `sector_rotation.fetch_nse_index_closes` already uses, login-free).

Design (desk conventions):
  * Computation is pure; I/O (fetching close files) lives in the caller.
    `compute_index_returns(universe, frames)` takes frames already fetched:
      {index_name: DataFrame with "Index Date" + "Closing Index Value" rows}
    so the module is stdlib-only and testable without network.
  * Coverage-honest: every result carries {have, total, missing}. Missing input
    -> None, never 0; a missing number is never ranked as a zero.
  * No master /100, no cheap/expensive labels — context, not a signal.

SwingEdge default view is the 3M table (sort by name/3M excess/drawdown), so
the primary return field is `ret_3m`. Callers pass frames spanning the window
they want scored; the module computes return over the available span.
"""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

#: Default period label (SwingEdge default view sorts by 3M excess).
PERIOD_LABEL = "3m"

#: Sessions per period, used by callers that build frames from session dates.
SESSIONS_1D = 1
SESSIONS_1W = 5
SESSIONS_1M = 21
SESSIONS_3M = 63
SESSIONS_6M = 126
SESSIONS_1Y = 252

#: Nifty 500 is the excess-return benchmark (matches SwingEdge's compare base).
BENCHMARK_NAME = "Nifty 500"


def _closes(frame) -> list[float] | None:
    """Closing values oldest-first, or None if not usable."""
    if frame is None or getattr(frame, "empty", True):
        return None
    if "Closing Index Value" not in frame.columns:
        return None
    c = pd.to_numeric(frame["Closing Index Value"], errors="coerce").dropna()
    return [float(v) for v in c] if len(c) else None


def _first_last_close(frame):
    """(first_close, last_close) oldest-first, or (None, None)."""
    closes = _closes(frame)
    if closes is None or len(closes) < 2:
        return None, None
    return closes[0], closes[-1]


def _pct_change(first: float | None, last: float | None) -> float | None:
    if first is None or last is None or first <= 0:
        return None
    return round((last / first - 1) * 100, 2)


def excess_vs_benchmark(index_ret: float | None,
                        benchmark_ret: float | None) -> float | None:
    """Index return minus benchmark return in percentage points."""
    if index_ret is None or benchmark_ret is None:
        return None
    return round(index_ret - benchmark_ret, 2)


def trend_label(ret: float | None) -> str | None:
    """Uptrend / Downtrend / Mixed from a return; None when missing."""
    if ret is None:
        return None
    if ret > 0:
        return "Uptrend"
    if ret < 0:
        return "Downtrend"
    return "Mixed"


def drawdown_pct(closes: list[float]) -> float | None:
    """Max peak-to-trough drawdown over `closes`, in %, or None."""
    if closes is None or len(closes) < 2:
        return None
    peak = closes[0]
    worst = 0.0
    for c in closes[1:]:
        if c > peak:
            peak = c
        dd = (c - peak) / peak * 100
        if dd < worst:
            worst = dd
    return round(worst, 2)


def vol_20d(closes: list[float]) -> float | None:
    """20-session volatility, annualised (% × √252), or None if < 21 closes."""
    if closes is None or len(closes) < 21:
        return None
    rets = []
    for i in range(1, len(closes)):
        if closes[i - 1] <= 0:
            continue
        rets.append((closes[i] - closes[i - 1]) / closes[i - 1])
    if len(rets) < 2:
        return None
    window = rets[-20:]
    mean = sum(window) / len(window)
    var = sum((r - mean) ** 2 for r in window) / (len(window) - 1)
    return round(math.sqrt(var) * math.sqrt(252) * 100, 2)


def compute_index_returns(universe: list[dict[str, Any]],
                          frames: dict[str, Any]) -> list[dict[str, Any]]:
    """
    One result dict per index in `universe`.

    universe entries: {symbol, name, category, status}
    frames: {index_name: DataFrame} with "Index Date" + "Closing Index Value"

    Result:
      {symbol, name, category, status,
       ret_3m, excess_3m, trend, drawdown_pct, vol_20d,
       coverage: {have, total, missing}}
    """
    # First pass: return over available span per index; capture benchmark ret.
    span_ret: dict[str, float | None] = {}
    closes_by_index: dict[str, list[float] | None] = {}
    for entry in universe:
        name = entry["name"]
        frame = frames.get(name)
        closes = _closes(frame)
        closes_by_index[name] = closes
        first, last = _first_last_close(frame)
        span_ret[name] = _pct_change(first, last)

    benchmark_ret = span_ret.get(BENCHMARK_NAME)

    results: list[dict[str, Any]] = []
    total_fields = 5  # ret_3m, excess_3m, trend, drawdown_pct, vol_20d

    for entry in universe:
        name = entry["name"]
        ret = span_ret[name]
        closes = closes_by_index[name]
        missing: list[str] = []

        excess = excess_vs_benchmark(ret, benchmark_ret)
        trend = trend_label(ret)
        dd = drawdown_pct(closes) if closes else None
        vol = vol_20d(closes) if closes else None

        for field, value in (("ret_3m", ret), ("excess_3m", excess),
                             ("trend", trend), ("drawdown_pct", dd),
                             ("vol_20d", vol)):
            if value is None:
                missing.append(field)

        results.append({
            "symbol": entry["symbol"],
            "name": name,
            "category": entry.get("category"),
            "status": entry.get("status"),
            "ret_3m": ret,
            "excess_3m": excess,
            "trend": trend,
            "drawdown_pct": dd,
            "vol_20d": vol,
            "coverage": {
                "have": total_fields - len(missing),
                "total": total_fields,
                "missing": missing,
            },
        })

    return results


__all__ = [
    "compute_index_returns", "excess_vs_benchmark", "trend_label",
    "drawdown_pct", "vol_20d", "PERIOD_LABEL", "BENCHMARK_NAME",
    "SESSIONS_1D", "SESSIONS_1W", "SESSIONS_1M", "SESSIONS_3M",
    "SESSIONS_6M", "SESSIONS_1Y",
]

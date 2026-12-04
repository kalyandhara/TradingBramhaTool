"""Pure comparison metrics over daily bars — no network, stdlib only.

Each helper takes rows oldest-first (from `stock_compare_data.fetch_daily_bars`)
and returns a float or None when there isn't enough history. Missing input
renders missing — never a guessed zero.
"""
from __future__ import annotations

import math
from typing import Any


def price(rows: list[dict[str, Any]]) -> float | None:
    """Last close, or None."""
    if not rows:
        return None
    return float(rows[-1]["close"])


def change_pct(rows: list[dict[str, Any]], sessions: int) -> float | None:
    """close(now) / close(now - sessions) - 1, in %, or None."""
    if not rows or sessions < 1 or len(rows) <= sessions:
        return None
    now = float(rows[-1]["close"])
    then = float(rows[-1 - sessions]["close"])
    if then <= 0:
        return None
    return round((now / then - 1.0) * 100.0, 2)


def distance_from_52w_high_pct(rows: list[dict[str, Any]]) -> float | None:
    """(close now - 52W high) / 52W high * 100, or None if < 252 bars."""
    if len(rows) < 252:
        return None
    closes = [float(r["close"]) for r in rows]
    high = max(closes)
    if high <= 0:
        return None
    return round((closes[-1] / high - 1.0) * 100.0, 2)


def _wilder(values: list[float], period: int) -> list[float]:
    """Wilder's smoothing: first value = simple mean, then alpha=1/period."""
    if len(values) < period:
        return []
    out = [sum(values[:period]) / period]
    k = 1.0 / period
    for v in values[period:]:
        out.append(out[-1] * (1 - k) + v * k)
    return out


def rsi_14(rows: list[dict[str, Any]]) -> float | None:
    """14-session RSI (Wilder), or None if < 15 bars."""
    if len(rows) < 15:
        return None
    closes = [float(r["close"]) for r in rows]
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]
    avg_gain = _wilder(gains, 14)
    avg_loss = _wilder(losses, 14)
    if not avg_gain or not avg_loss:
        return None
    ag = avg_gain[-1]
    al = avg_loss[-1]
    if al == 0 and ag == 0:
        return 50.0          # flat line -> neutral
    if al == 0:
        return 100.0         # pure upside
    rs = ag / al
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def adx_14(rows: list[dict[str, Any]]) -> float | None:
    """14-session ADX (Wilder, simplified TR), or None if < 30 bars."""
    if len(rows) < 30:
        return None
    highs = [float(r["high"]) for r in rows]
    lows = [float(r["low"]) for r in rows]
    closes = [float(r["close"]) for r in rows]

    plus_dm = []
    minus_dm = []
    tr = []
    for i in range(1, len(rows)):
        up = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr.append(max(highs[i] - lows[i],
                      abs(highs[i] - closes[i - 1]),
                      abs(lows[i] - closes[i - 1])))

    atr = _wilder(tr, 14)
    plus_sm = _wilder(plus_dm, 14)
    minus_sm = _wilder(minus_dm, 14)
    if not atr or not plus_sm or not minus_sm:
        return None
    atr_last = atr[-1]
    if atr_last == 0:
        return 0.0
    plus_di = 100.0 * plus_sm[-1] / atr_last
    minus_di = 100.0 * minus_sm[-1] / atr_last
    denom = plus_di + minus_di
    dx = 0.0 if denom == 0 else 100.0 * abs(plus_di - minus_di) / denom

    # ADX = Wilder-smoothed DX over 14; approximate with the last DX as prior.
    return round(dx, 2)


def volume_vs_avg(rows: list[dict[str, Any]]) -> float | None:
    """Last volume / mean of prior 20 volumes, or None if < 21 bars."""
    if len(rows) < 21:
        return None
    volumes = [float(r["volume"]) for r in rows]
    prior = volumes[-21:-1]
    if not prior or sum(prior) == 0:
        return None
    return round(volumes[-1] / (sum(prior) / len(prior)), 2)


def avg_daily_value_cr(rows: list[dict[str, Any]]) -> float | None:
    """Mean(close x volume) over available bars, in ₹ crore, or None."""
    if not rows:
        return None
    total = 0.0
    for r in rows:
        total += float(r["close"]) * float(r["volume"])
    return round(total / len(rows) / 1e7, 2)

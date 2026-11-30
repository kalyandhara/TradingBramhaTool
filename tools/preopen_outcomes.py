"""preopen_outcomes.py — how an auction gap ended the day, from the bhavcopy.

Day-level only, on purpose: the bhavcopy's OHLC is free, archived, and not bound
by Yahoo's ~60-day limit on 5-minute bars, so the record can grow for years and
be backfilled. With d = sign(adjusted gap):

  gap_filled  d > 0: low  ≤ adjusted previous close
              d < 0: high ≥ adjusted previous close
  held        d × (close − adjusted previous close) > 0
  *_vs_iep_pct  open / close against the auction price (IEP)

No bhavcopy row → every field but the symbol is None ("after close"), never 0.
A flat gap (d = 0) keeps its prices but has no held / filled verdict.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

MIN_SESSIONS = 10   # untested prior — fewer stored sessions than this → no average


@dataclass(frozen=True)
class Outcome:
    symbol: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    open_vs_iep_pct: float | None = None
    close_vs_iep_pct: float | None = None
    gap_filled: bool | None = None
    held: bool | None = None


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x          # NaN → None


def compute_outcome(symbol: str, iep: float | None, adj_prev_close: float | None,
                    adj_gap_pct: float | None, bhav_row: dict | None) -> Outcome:
    if not bhav_row:
        return Outcome(symbol)
    o, h, l, c = (_num(bhav_row.get(k)) for k in ("open", "high", "low", "close"))
    pct = (lambda px: (px / iep - 1) * 100 if (px is not None and iep) else None)
    d = 0 if adj_gap_pct is None else (1 if adj_gap_pct > 0 else -1 if adj_gap_pct < 0 else 0)
    filled = held = None
    if d and adj_prev_close:
        if d > 0 and l is not None:
            filled = l <= adj_prev_close
        elif d < 0 and h is not None:
            filled = h >= adj_prev_close
        if c is not None:
            held = d * (c - adj_prev_close) > 0
    return Outcome(symbol, o, h, l, c, pct(o), pct(c), filled, held)


def turnover_avg(history: pd.DataFrame, symbols: list[str], sessions: int = 20) -> dict[str, float | None]:
    """Mean ₹ turnover over each symbol's last `sessions` stored sessions."""
    out: dict[str, float | None] = {s: None for s in symbols}
    if history is None or history.empty:
        return out
    h = history[history["symbol"].isin(symbols)].sort_values("trade_date")
    for sym, g in h.groupby("symbol"):
        tail = g["turnover"].dropna().tail(sessions)
        if len(tail) >= MIN_SESSIONS:
            out[sym] = float(tail.mean())
    return out

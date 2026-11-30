"""Stock comparison data layer — local daily bars from rec_audit.db.

Read-only sqlite access to `price_bars` (symbol, date, open, high, low, close,
volume). No network, no scheduled fetch. Missing symbol -> [], never a guess.
"""
from __future__ import annotations

import os
import sqlite3
from typing import Any

#: rec_audit.db lives next to this file in tools/.
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rec_audit.db")


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{_DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def fetch_daily_bars(symbol: str, days: int = 400) -> list[dict[str, Any]]:
    """Return up to `days` daily bars for `symbol`, oldest first.

    Each row: {date, open, high, low, close, volume}. Empty list when the
    symbol has no bars (never a fabricated row).
    """
    if not symbol or not symbol.strip():
        return []
    try:
        with _connect() as con:
            rows = con.execute(
                "SELECT date, open, high, low, close, volume "
                "FROM price_bars WHERE symbol = ? "
                "ORDER BY date ASC LIMIT ?",
                (symbol.strip(), int(days)),
            ).fetchall()
    except sqlite3.Error:
        return []
    return [
        {
            "date": r["date"],
            "open": r["open"],
            "high": r["high"],
            "low": r["low"],
            "close": r["close"],
            "volume": r["volume"],
        }
        for r in rows
    ]


def latest_close(rows: list[dict[str, Any]]) -> float | None:
    """Close of the last row, or None when there are no rows."""
    if not rows:
        return None
    return float(rows[-1]["close"])

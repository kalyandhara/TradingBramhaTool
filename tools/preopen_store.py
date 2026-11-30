"""preopen_store.py — tools/preopen.db, the pre-open gap ledger.

NSE serves only the LATEST auction; a day not captured is gone for good. So this
is a ledger (retention category b, rule `b-preopen`), not a cache.

Tables
  auction_snapshots  one row per (trade_date, symbol): the auction, ex-date adjusted
  gap_reasons        every reason row (T0/T1/T1b/T2/NONE) with its provenance
  gap_outcomes       day result from the bhavcopy (filled later by preopen_job)
  bhav_turnover      per-session ₹ turnover, for the 20-session average
  runs               one row per job run (rows, card size, error)

`trade_date` is always the IST date the FEED reports (lastUpdateTime), never the
machine clock — the machine runs on US Eastern time. A provisional snapshot
(captured before 09:08 IST, auction still forming) never overwrites a final one.
"""
from __future__ import annotations

import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "preopen.db"
FINAL_AFTER = time(9, 8)

_SNAP_COLS = ("trade_date", "symbol", "series", "prev_close", "iep", "gap_pct", "adj_prev_close",
              "adj_gap_pct", "factor", "ca_subjects", "ca_flag", "at_band", "final_qty",
              "auction_value", "buy_qty", "sell_qty", "mcap", "fo", "provisional",
              "updated_at", "captured_at")
_REASON_COLS = ("symbol", "tier", "bucket", "text", "source_ref", "url", "derivation",
                "confidence", "is_primary", "later_today")
_OUTCOME_COLS = ("symbol", "open", "high", "low", "close", "open_vs_iep_pct",
                 "close_vs_iep_pct", "gap_filled", "held")

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS auction_snapshots (
  {", ".join(_SNAP_COLS)}, PRIMARY KEY (trade_date, symbol));
CREATE TABLE IF NOT EXISTS gap_reasons (
  trade_date, {", ".join(_REASON_COLS)}, PRIMARY KEY (trade_date, symbol, tier, source_ref));
CREATE TABLE IF NOT EXISTS gap_outcomes (
  trade_date, {", ".join(_OUTCOME_COLS)}, computed_at, PRIMARY KEY (trade_date, symbol));
CREATE TABLE IF NOT EXISTS bhav_turnover (
  trade_date, symbol, turnover, PRIMARY KEY (trade_date, symbol));
CREATE TABLE IF NOT EXISTS runs (
  trade_date, run_at, n_rows, n_card, error, PRIMARY KEY (trade_date, run_at));
"""


@contextmanager
def _connect(db_path):
    """Commit on success and ALWAYS close. sqlite3's own `with conn:` only commits,
    leaving the file open — on Windows that blocks deleting or replacing it."""
    c = sqlite3.connect(str(db_path))
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db(db_path=DB_PATH) -> None:
    with _connect(db_path) as c:
        c.executescript(_SCHEMA)


def save_snapshot(rows, fo: set[str], *, captured_at: datetime,
                  db_path=DB_PATH) -> tuple[str | None, int]:
    """Upsert AdjustedRows. Returns (trade_date, rows_written); (None, 0) if none dated."""
    dated = [a for a in rows if a.row.updated_at is not None]
    if not dated:
        return None, 0
    trade_date = Counter(a.row.updated_at.date() for a in dated).most_common(1)[0][0].isoformat()
    recs = []
    for a in dated:
        r = a.row
        if r.updated_at.date().isoformat() != trade_date:
            continue
        recs.append((trade_date, r.symbol, r.series, r.prev_close, r.iep, r.gap_pct,
                     a.adj_prev_close, a.adj_gap_pct, a.factor, " | ".join(a.ca_subjects),
                     int(a.ca_flag), int(a.at_band), r.final_qty, r.auction_value, r.buy_qty,
                     r.sell_qty, r.mcap, int(r.symbol in fo),
                     int(r.updated_at.time() < FINAL_AFTER),
                     r.updated_at.isoformat(sep=" "), captured_at.isoformat(sep=" ")))
    upd = ", ".join(f"{c}=excluded.{c}" for c in _SNAP_COLS[2:])
    init_db(db_path)
    with _connect(db_path) as c:
        c.executemany(
            f"INSERT INTO auction_snapshots ({', '.join(_SNAP_COLS)}) "
            f"VALUES ({', '.join('?' * len(_SNAP_COLS))}) "
            f"ON CONFLICT(trade_date, symbol) DO UPDATE SET {upd} "
            f"WHERE excluded.provisional <= auction_snapshots.provisional", recs)
    return trade_date, len(recs)


def save_reasons(trade_date: str, reasons, db_path=DB_PATH) -> int:
    """Replace the day's reason rows (any object with the ReasonRow attributes)."""
    init_db(db_path)
    recs = [(trade_date, *[_cell(getattr(r, k, None)) for k in _REASON_COLS]) for r in reasons]
    with _connect(db_path) as c:
        c.execute("DELETE FROM gap_reasons WHERE trade_date=?", (trade_date,))
        c.executemany(f"INSERT OR REPLACE INTO gap_reasons (trade_date, {', '.join(_REASON_COLS)}) "
                      f"VALUES ({', '.join('?' * (len(_REASON_COLS) + 1))})", recs)
    return len(recs)


def save_outcomes(trade_date: str, outcomes, db_path=DB_PATH) -> int:
    init_db(db_path)
    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    recs = [(trade_date, *[_cell(getattr(o, k)) for k in _OUTCOME_COLS], now) for o in outcomes]
    with _connect(db_path) as c:
        c.executemany(f"INSERT OR REPLACE INTO gap_outcomes (trade_date, {', '.join(_OUTCOME_COLS)}, "
                      f"computed_at) VALUES ({', '.join('?' * (len(_OUTCOME_COLS) + 2))})", recs)
    return len(recs)


def save_bhav(trade_date: str, frame: pd.DataFrame, db_path=DB_PATH) -> int:
    """Store one session's per-symbol ₹ turnover (from screener_pipeline's frame)."""
    init_db(db_path)
    recs = [(trade_date, str(s), float(t)) for s, t in zip(frame["symbol"], frame["turnover"])
            if pd.notna(t)]
    with _connect(db_path) as c:
        c.executemany("INSERT OR REPLACE INTO bhav_turnover VALUES (?,?,?)", recs)
    return len(recs)


def bhav_dates(db_path=DB_PATH) -> list[str]:
    init_db(db_path)
    with _connect(db_path) as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT trade_date FROM bhav_turnover ORDER BY trade_date DESC")]


def load_bhav_history(before: str, sessions: int = 20, db_path=DB_PATH) -> pd.DataFrame:
    init_db(db_path)
    with _connect(db_path) as c:
        return pd.read_sql_query(
            "SELECT * FROM bhav_turnover WHERE trade_date IN (SELECT DISTINCT trade_date "
            "FROM bhav_turnover WHERE trade_date < ? ORDER BY trade_date DESC LIMIT ?)",
            c, params=(before, sessions))


def _cell(v):
    return int(v) if isinstance(v, bool) else v


def load_card(trade_date: str, db_path=DB_PATH) -> pd.DataFrame:
    """Snapshot ⟕ primary reason ⟕ outcome, plus `to_avg` (₹, 20 stored sessions)."""
    from preopen_outcomes import turnover_avg
    init_db(db_path)
    with _connect(db_path) as c:
        df = pd.read_sql_query(
            "SELECT s.*, r.tier AS reason_tier, r.bucket AS reason_bucket, r.text AS reason_text, "
            "r.url AS reason_url, " + ", ".join(f"o.{k}" for k in _OUTCOME_COLS[1:]) +
            " FROM auction_snapshots s "
            "LEFT JOIN gap_reasons r ON r.trade_date=s.trade_date AND r.symbol=s.symbol AND r.is_primary=1 "
            "LEFT JOIN gap_outcomes o ON o.trade_date=s.trade_date AND o.symbol=s.symbol "
            "WHERE s.trade_date=? ORDER BY s.symbol", c, params=(trade_date,))
    avg = turnover_avg(load_bhav_history(trade_date, db_path=db_path), list(df["symbol"]))
    df["to_avg"] = df["symbol"].map(avg).astype(float)
    return df


def load_reasons(trade_date: str, db_path=DB_PATH) -> pd.DataFrame:
    init_db(db_path)
    with _connect(db_path) as c:
        return pd.read_sql_query("SELECT * FROM gap_reasons WHERE trade_date=? ORDER BY symbol, tier",
                                 c, params=(trade_date,))


def trade_dates(db_path=DB_PATH) -> list[str]:
    init_db(db_path)
    with _connect(db_path) as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT trade_date FROM auction_snapshots ORDER BY trade_date DESC")]


def dates_missing_outcomes(db_path=DB_PATH, days: int = 10) -> list[str]:
    """Among the newest `days` stored trade dates, those with no outcome rows yet."""
    init_db(db_path)
    with _connect(db_path) as c:
        have = {r[0] for r in c.execute("SELECT DISTINCT trade_date FROM gap_outcomes")}
    return [d for d in trade_dates(db_path)[:days] if d not in have]


def log_run(trade_date: str | None, *, n_rows: int, n_card: int, error: str | None,
            run_at: datetime | None = None, db_path=DB_PATH) -> None:
    init_db(db_path)
    with _connect(db_path) as c:
        c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                  (trade_date, (run_at or datetime.now()).isoformat(sep=" ", timespec="seconds"),
                   n_rows, n_card, error))


def last_run_for(trade_date: str, db_path=DB_PATH) -> dict | None:
    """The newest run row for one trade date (its error is what the card shows)."""
    init_db(db_path)
    with _connect(db_path) as c:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM runs WHERE trade_date=? ORDER BY run_at DESC LIMIT 1",
                      (trade_date,)).fetchone()
    return dict(r) if r else None


def has_clean_run(trade_date: str, db_path=DB_PATH) -> bool:
    """True when some run stored this trade date without any error."""
    init_db(db_path)
    with _connect(db_path) as c:
        return c.execute("SELECT 1 FROM runs WHERE trade_date=? AND error IS NULL LIMIT 1",
                         (trade_date,)).fetchone() is not None


def last_run(db_path=DB_PATH) -> dict | None:
    init_db(db_path)
    with _connect(db_path) as c:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM runs ORDER BY run_at DESC LIMIT 1").fetchone()
    return dict(r) if r else None

#!/usr/bin/env python3
"""
portfolio_db.py
Local SQLite persistence for the dashboard's Portfolio Tracker, Watchlist, and
Alerts — used by dashboard_app.py. No server, no Postgres: a single file
(trading_bramha.db) next to pipeline.log.

Alert conditions are structured (category/metric/operator/threshold), never
free-text eval'd, so checking them is just a comparison — see
dashboard_app.py's check_alert() for the on-refresh evaluation logic.
"""

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd

TOOLS_DIR = Path(__file__).resolve().parent
DB_PATH = TOOLS_DIR / "trading_bramha.db"

ALERT_CATEGORIES = ["Price", "Pattern", "Volume", "Earnings", "Performance"]
ALERT_METRICS = {
    "Price": ["close"],
    "Volume": ["volume_ratio"],
    "Pattern": ["total_score", "wave_pos", "rsi_60_40"],
    "Performance": ["portfolio_pl_pct"],
    "Earnings": [],  # uses target_date instead of metric/operator/threshold
}
ALERT_OPERATORS = [">", "<", ">=", "<=", "=="]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                entry_price REAL NOT NULL,
                quantity REAL NOT NULL,
                entry_date TEXT NOT NULL,
                stop_loss REAL,
                target REAL,
                status TEXT NOT NULL DEFAULT 'open',
                closed_price REAL,
                closed_date TEXT,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS watchlist (
                symbol TEXT PRIMARY KEY,
                added_date TEXT NOT NULL,
                notes TEXT
            );

            -- Named watchlists (2026-10-22). `watchlist` above stays the
            -- DEFAULT list, so every "♥ Add to watchlist" button and the
            -- Watchlist page keep working untouched; these are the extra,
            -- user-named lists the Home rail can switch between.
            CREATE TABLE IF NOT EXISTS watchlists (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS watchlist_items (
                list_id    INTEGER NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
                symbol     TEXT NOT NULL,
                added_date TEXT NOT NULL,
                PRIMARY KEY (list_id, symbol)
            );

            -- UI-2 (2026-09-10). ONE note per symbol, for every surface that
            -- shows one. The Watchlist had `watchlist.notes`, which is scoped to
            -- membership: remove a name and the note goes with it, and a note on
            -- a Scanner-Hub row had nowhere to live at all. A second store keyed
            -- differently would have been the "Vol Spike means four numbers"
            -- failure again, so there is one table and `watchlist.notes` is
            -- migrated into it rather than kept alongside.
            CREATE TABLE IF NOT EXISTS symbol_notes (
                symbol     TEXT PRIMARY KEY,
                note       TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                category TEXT NOT NULL,
                metric TEXT,
                operator TEXT,
                threshold,
                target_date TEXT,
                note TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_date TEXT NOT NULL,
                last_triggered_date TEXT
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE TABLE IF NOT EXISTS scanner_saved (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                scanner_name TEXT NOT NULL,
                pattern_type TEXT,
                notes TEXT,
                saved_date TEXT NOT NULL,
                UNIQUE(symbol, scanner_name)
            );

            -- Daily Opportunity Hub shortlist. One row per symbol per run date,
            -- so the table doubles as a track record: what did the funnel like on
            -- a given day, and what happened next. `market_regime` and
            -- `market_verdict` are stored WITH each row on purpose — a shortlist
            -- produced on a STAND DOWN day must never be read later as if the
            -- tape had been supportive.
            CREATE TABLE IF NOT EXISTS daily_opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TEXT NOT NULL,
                rank INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                score REAL,
                overall_rating INTEGER,
                confluence INTEGER,
                scanners TEXT,
                sector TEXT,
                industry TEXT,
                momentum REAL,
                close REAL,
                entry REAL,
                stop REAL,
                target REAL,
                market_regime TEXT,
                market_verdict TEXT,
                universe_size INTEGER,
                notes TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(run_date, symbol)
            );
            """
        )
        # CREATE TABLE IF NOT EXISTS never alters a table that already exists, so
        # columns added after the first release need an explicit backfill or a
        # machine that has been running the job just silently keeps the old
        # schema and the new INSERT fails.
        # `initial_stop` is the stop a position was OPENED with, and it is what
        # defines 1R (R-multiple framework). `stop_loss` may be raised later as
        # the trade is managed; measuring R against the raised stop silently
        # redefines what -1R meant, and the Portfolio page did exactly that.
        #
        # Backfilled from `stop_loss` once, for rows added before the column
        # existed. That is exact for every row the desk can have written: until
        # this column, nothing in the app ever MOVED `stop_loss` (the only
        # `update_position` caller was `close_position`), so stop_loss still is
        # the stop each position was opened with. The UPDATE only touches NULLs,
        # so it is a no-op on every later start.
        _add_missing_columns(conn, "positions", {"initial_stop": "REAL"})
        conn.execute("UPDATE positions SET initial_stop = stop_loss "
                     "WHERE initial_stop IS NULL AND stop_loss IS NOT NULL")
        _add_missing_columns(conn, "daily_opportunities", {
            "families": "INTEGER",        # independent scanner families hit
            "family_names": "TEXT",
            "edge_points": "REAL",        # family-capped weight the score spent
            "risk_flags": "TEXT",         # bearish scanners that also fired
            # A0 (2026-10-22): which code + weights made the pick, and whether
            # entry/stop/target came from the scanner card or the default plan.
            "model_version": "TEXT",
            "plan_source": "TEXT",
        })
        # Full per-card snapshot for a run date (Opportunity Hub). Stores the
        # frozen hit payload as JSON so a historical run renders identically to
        # the day it fired, instead of being re-derived from today's prices.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_opportunity_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                rank INTEGER,
                card_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(run_date, symbol)
            );
            """
        )
        _ensure_watchlist_history(conn)
        # Red-flag evaluation history (B-191). One row per (symbol, flag key,
        # evaluation date) so the Stock Analyzer can say "new this quarter" or
        # "cleared in Q1" — first_seen, duration_quarters, momentum, resolved.
        # Keyed by run_date so each quarter's evaluation is a snapshot, not an
        # overwrite of what was true last quarter.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS red_flag_eval (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                flag_key TEXT NOT NULL,
                label TEXT NOT NULL,
                state TEXT NOT NULL,
                severity TEXT NOT NULL,
                source TEXT NOT NULL,
                detail TEXT,
                first_seen TEXT,
                duration_q INTEGER,
                momentum TEXT,
                resolved INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE(run_date, symbol, flag_key)
            );
            """
        )
        # Pick re-score (2026-11-26): the Overall Rating of every name in the
        # shortlist job's universe, one row per NSE session, so an open pick can
        # be ranked against the whole universe each night. Keyed by the session
        # the bars end on (IST by construction), never the machine's local date.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS universe_ratings (
                run_date TEXT NOT NULL,
                session_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                rating INTEGER, minervini INTEGER, technofunda INTEGER,
                canslim INTEGER, canslim_n INTEGER, ew_conf INTEGER,
                cs_near_high INTEGER, cs_volume INTEGER, cs_market INTEGER,
                cs_rs INTEGER,
                universe_rank INTEGER, universe_size INTEGER,
                model_version TEXT, created_at TEXT NOT NULL,
                PRIMARY KEY (session_date, symbol)
            );
            """
        )
        # Universe-wide RS rank walk (B-63b). A CACHE, not a journal: the walk is
        # recomputable from price history at any time, so a missing run_date
        # costs a recompute rather than a hole in a record. Keyed by run_date so
        # yesterday's grid is still readable after today's is written.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rs_rank_walk (
                run_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                universe TEXT NOT NULL,
                t30 INTEGER,
                t15 INTEGER,
                t5 INTEGER,
                t0 INTEGER,
                created_at TEXT NOT NULL,
                UNIQUE(run_date, symbol, universe)
            );
            """
        )
        # in_universe says whether the name is a CONSTITUENT or was ranked as a
        # guest against the universe's distribution. It was missing from the
        # first release, and the consequence was not a blank but a WRONG mark:
        # `r.get("in_universe")` read None for every stored row, so the "ranked
        # against, not within" asterisk appeared on all of them and meant
        # nothing. Added here rather than in the CREATE so existing databases
        # migrate instead of keeping the old shape silently.
        _add_missing_columns(conn, "rs_rank_walk", {"in_universe": "INTEGER"})
        # Symbol -> canonical NSE macro sector (B-64, tools/sectors.py), cached
        # by CALENDAR MONTH. A CACHE, not a journal: every row is recomputable
        # from NSE's constituent CSV, so a missing period costs one fetch rather
        # than a hole in a record.
        #
        # Monthly because that is the rate the underlying fact changes. NSE
        # reconstitutes its indices semi-annually and reclassifies a name's macro
        # sector rarely; the 7-day fetch cache `sectors.symbol_map` already has is
        # about the CSV going stale, not about the sector moving. Keeping the
        # period in the key means a table rendered in September and the same table
        # rendered in October are each labelled with the vocabulary that was true
        # when they were drawn, instead of both being retro-labelled by today's.
        #
        # `sector` is NULLABLE on purpose and NULL means UNMAPPED, never
        # "Unknown" as a 23rd bucket — the same rule sectors.from_yahoo holds by
        # returning None rather than a nearest guess.
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sector_map (
                symbol TEXT NOT NULL,
                universe TEXT NOT NULL,
                sector TEXT,
                source TEXT NOT NULL,
                period TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(symbol, universe, period)
            );
            CREATE INDEX IF NOT EXISTS idx_sector_map_period
                ON sector_map(period, universe);

            -- Sector dimension, SCD2 (slowly changing dimension type 2). One row
            -- per (symbol, exchange, version); exactly one row per (symbol,
            -- exchange) carries is_current = 1 with effective_to IS NULL — that
            -- invariant is enforced by the ETL, not here. A CACHE, not a journal:
            -- every row is recomputable from NSE's constituent CSV, so a missing
            -- run costs one fetch rather than a hole in a record.
            CREATE TABLE IF NOT EXISTS sector_dim (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol        TEXT    NOT NULL,
                exchange      TEXT    NOT NULL,
                name          TEXT,
                isin          TEXT,
                sector        TEXT,
                industry      TEXT,
                effective_from TEXT   NOT NULL,
                effective_to   TEXT,
                is_current     INTEGER NOT NULL DEFAULT 1,
                listed_status  TEXT    NOT NULL DEFAULT 'LISTED',
                source         TEXT    NOT NULL,
                run_date       TEXT    NOT NULL,
                version        INTEGER NOT NULL DEFAULT 1,
                created_at     TEXT    NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS ux_sector_dim_sym_ex_ver
                ON sector_dim(symbol, exchange, version);
            CREATE INDEX IF NOT EXISTS idx_sector_dim_current
                ON sector_dim(symbol, exchange) WHERE is_current = 1;
            CREATE INDEX IF NOT EXISTS idx_sector_dim_listed
                ON sector_dim(listed_status);
            CREATE INDEX IF NOT EXISTS idx_sector_dim_effective
                ON sector_dim(effective_from, effective_to);
            """
        )
        conn.commit()
    finally:
        conn.close()


def save_rs_walk(ranks: dict, run_date: str | None = None,
                 universe: str = "nifty500") -> int:
    """MERGE the walk into `run_date` — upsert per symbol. Returns rows written.

    Deliberately not a delete-and-replace of the whole run. Two pages compute
    this grid with different GUESTS: the Watchlist ranks its own names, the
    Scanner Hub ranks that run's hits. A wholesale replace meant whichever ran
    last silently deleted the other's guests, and the column went blank on the
    page that was not looked at most recently — observed live, 2026-09-09.

    Merging is safe because every row inside one `run_date` is computed from the
    same day's prices: two computes on the same date agree about the
    constituents and differ only in which guests they carried.
    """
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        rows = [(run_date, sym, universe, r.get("t30"), r.get("t15"),
                 r.get("t5"), r.get("t0"), now,
                 1 if r.get("in_universe") else 0)
                for sym, r in ranks.items()]
        conn.executemany(
            "INSERT OR REPLACE INTO rs_rank_walk (run_date, symbol, universe,"
            " t30, t15, t5, t0, created_at, in_universe)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def get_rs_walk(run_date: str | None = None,
                universe: str = "nifty500") -> dict:
    """`{symbol: {t30, t15, t5, t0}}` for a run date, or the LATEST stored one.

    Returns `{}` when nothing is stored — the caller offers a recompute rather
    than rendering a column of blanks that looks like every name is unranked.
    """
    conn = get_connection()
    try:
        if run_date is None:
            row = conn.execute(
                "SELECT MAX(run_date) FROM rs_rank_walk WHERE universe = ?",
                (universe,)).fetchone()
            run_date = row[0] if row else None
            if not run_date:
                return {}
        cur = conn.execute(
            "SELECT symbol, t30, t15, t5, t0, in_universe FROM rs_rank_walk "
            "WHERE run_date = ? AND universe = ?", (run_date, universe))
        return {r[0]: {"t30": r[1], "t15": r[2], "t5": r[3], "t0": r[4],
                       "in_universe": bool(r[5]), "run_date": run_date}
                for r in cur.fetchall()}
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Sector map — the desk's monthly symbol -> canonical sector cache
# ──────────────────────────────────────────────────────────────────────────────

def current_period(when: "date | None" = None) -> str:
    """The cache bucket a date falls in: `YYYY-MM`."""
    return (when or date.today()).strftime("%Y-%m")


def save_sector_map(mapping: dict, universe: str = "nifty500",
                    source: str = "nse", period: str | None = None) -> int:
    """Upsert `{symbol: sector}` into one period. Returns rows written.

    MERGE, not delete-and-replace, for the reason `save_rs_walk` documents: two
    callers write this table with different symbol sets (the universe fetch
    writes constituents, a by-name lookup writes guests), and a wholesale
    replace meant whichever ran last silently dropped the other's rows.

    A None value is STORED rather than skipped. "We looked and NSE has no macro
    sector for this name" and "we never looked" are different facts, and only
    storing the first lets `get_sector_map` tell them apart — otherwise every
    unmapped name is re-fetched on every render forever.
    """
    period = period or current_period()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        rows = [(str(sym).strip().upper(), universe,
                 (str(sec).strip() or None) if sec else None,
                 source, period, now)
                for sym, sec in mapping.items() if str(sym).strip()]
        conn.executemany(
            "INSERT OR REPLACE INTO sector_map"
            " (symbol, universe, sector, source, period, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def get_sector_map(universe: str | None = None, period: str | None = None,
                   symbols=None) -> dict:
    """`{SYMBOL: sector_or_None}` for a period — THIS month unless told otherwise.

    `universe=None` merges every universe stored for the period. That is the
    form the dashboard wants: a screener hit can be any listed name, and asking
    "which universe was this cached under" at render time would make a table's
    sector column depend on which list the page happened to think it was showing.
    A symbol present under two universes carries the same NSE label in both, so
    the merge has nothing to resolve.

    Returns `{}` when the period is empty, which the caller reads as a cache MISS
    and refills — distinct from a dict of Nones, which is a period that was
    fetched and genuinely had no label for those names.
    """
    period = period or current_period()
    sql = "SELECT symbol, sector FROM sector_map WHERE period = ?"
    args: list = [period]
    if universe:
        sql += " AND universe = ?"
        args.append(universe)
    if symbols is not None:
        syms = [str(s).strip().upper() for s in symbols if str(s).strip()]
        if not syms:
            return {}
        sql += f" AND symbol IN ({','.join('?' * len(syms))})"
        args.extend(syms)
    conn = get_connection()
    try:
        return {r[0]: r[1] for r in conn.execute(sql, args).fetchall()}
    finally:
        conn.close()


def sector_map_periods() -> list:
    """Stored periods, newest first — what the cache actually holds."""
    conn = get_connection()
    try:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT period FROM sector_map ORDER BY period DESC")]
    finally:
        conn.close()


def prune_sector_map(keep: int = 6) -> int:
    """Drop all but the `keep` newest periods. Returns rows deleted.

    The history is worth something (it is how a reclassification becomes
    visible), but not unboundedly — this is a cache of a fact anyone can refetch.
    """
    periods = sector_map_periods()
    if len(periods) <= keep:
        return 0
    drop = periods[keep:]
    conn = get_connection()
    try:
        cur = conn.execute(
            f"DELETE FROM sector_map WHERE period IN ({','.join('?' * len(drop))})",
            drop)
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Sector dimension (SCD2) query API
# ──────────────────────────────────────────────────────────────────────────────

def get_current_sector(symbol: str, exchange: str = "NSE") -> str | None:
    """Current sector for a symbol/exchange, or None if unmapped/missing."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT sector FROM sector_dim "
            "WHERE symbol = ? AND exchange = ? AND is_current = 1 "
            "ORDER BY version DESC LIMIT 1",
            (symbol.upper(), exchange),
        ).fetchone()
        return row["sector"] if row else None
    finally:
        conn.close()


def get_current_map(exchange: str | None = None) -> dict[tuple[str, str], dict]:
    """All current (is_current = 1) rows, keyed by (symbol, exchange)."""
    conn = get_connection()
    try:
        if exchange:
            rows = conn.execute(
                "SELECT * FROM sector_dim WHERE is_current = 1 AND exchange = ?",
                (exchange,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM sector_dim WHERE is_current = 1"
            ).fetchall()
        return {(r["symbol"], r["exchange"]): dict(r) for r in rows}
    finally:
        conn.close()


def get_history(symbol: str, exchange: str) -> list[dict]:
    """All versions for a symbol/exchange, newest first."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_dim "
            "WHERE symbol = ? AND exchange = ? "
            "ORDER BY version DESC, effective_from DESC",
            (symbol.upper(), exchange),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_sector_as_of(symbol: str, exchange: str, date: str) -> str | None:
    """Sector in force on `date` (YYYY-MM-DD): effective_from <= date AND
    (effective_to IS NULL OR date <= effective_to). Newest matching row wins."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT sector FROM sector_dim "
            "WHERE symbol = ? AND exchange = ? "
            "AND effective_from <= ? "
            "AND (effective_to IS NULL OR ? <= effective_to) "
            "ORDER BY version DESC, effective_from DESC LIMIT 1",
            (symbol.upper(), exchange, date, date),
        ).fetchone()
        return row["sector"] if row else None
    finally:
        conn.close()


def get_reclassifications(since: str, until: str) -> list[dict]:
    """Rows whose sector changed between `since` and `until` (by effective_from).

    Returns current-version rows whose sector differs from their immediate
    predecessor version for the same (symbol, exchange).
    """
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_dim "
            "WHERE is_current = 1 AND effective_from BETWEEN ? AND ?",
            (since, until),
        ).fetchall()
        out: list[dict] = []
        for r in rows:
            prev = conn.execute(
                "SELECT sector FROM sector_dim "
                "WHERE symbol = ? AND exchange = ? AND version < ? "
                "ORDER BY version DESC LIMIT 1",
                (r["symbol"], r["exchange"], r["version"]),
            ).fetchone()
            if prev is not None and prev["sector"] != r["sector"]:
                d = dict(r)
                d["previous_sector"] = prev["sector"]
                out.append(d)
        return out
    finally:
        conn.close()


def get_newly_listed(since: str) -> list[dict]:
    """Version-1 rows (first appearance) with effective_from >= since."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_dim "
            "WHERE version = 1 AND effective_from >= ? "
            "ORDER BY effective_from DESC",
            (since,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_delisted(since: str) -> list[dict]:
    """Rows with listed_status = 'DELISTED' and effective_to >= since."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_dim "
            "WHERE listed_status = 'DELISTED' AND effective_to IS NOT NULL "
            "AND effective_to >= ? "
            "ORDER BY effective_to DESC",
            (since,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def sector_dim_stats() -> dict:
    """Counts: current, delisted, total_versions, by exchange."""
    conn = get_connection()
    try:
        current = conn.execute(
            "SELECT COUNT(*) FROM sector_dim WHERE is_current = 1"
        ).fetchone()[0]
        delisted = conn.execute(
            "SELECT COUNT(*) FROM sector_dim WHERE listed_status = 'DELISTED'"
        ).fetchone()[0]
        total_versions = conn.execute(
            "SELECT COUNT(*) FROM sector_dim"
        ).fetchone()[0]
        by_exchange = {
            r[0]: r[1] for r in conn.execute(
                "SELECT exchange, COUNT(*) FROM sector_dim GROUP BY exchange"
            )
        }
        return {
            "current": current,
            "delisted": delisted,
            "total_versions": total_versions,
            "by_exchange": by_exchange,
        }
    finally:
        conn.close()


def _add_missing_columns(conn, table: str, columns: dict[str, str]) -> None:
    """ALTER TABLE ADD COLUMN for any column not already present."""
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, decl in columns.items():
        if name not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


# ──────────────────────────────────────────────────────────────────────────────
# Positions
# ──────────────────────────────────────────────────────────────────────────────

def add_position(symbol: str, entry_price: float, quantity: float, entry_date: str,
                  stop_loss: float | None = None, target: float | None = None,
                  notes: str = "") -> int:
    """Open a position. Its opening ``stop_loss`` is also frozen as
    ``initial_stop`` — the stop that defines 1R for the life of the trade."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO positions (symbol, entry_price, quantity, entry_date, "
            "stop_loss, initial_stop, target, status, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)",
            (symbol.upper(), entry_price, quantity, entry_date, stop_loss,
             stop_loss, target, notes),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


#: `initial_stop` is deliberately NOT editable here: it is set once, at entry.
#: Raising the stop is `update_position(id, stop_loss=...)`; rewriting what the
#: trade risked on day one is not an operation the journal offers.
_POSITION_COLUMNS = frozenset({
    "symbol", "entry_price", "quantity", "entry_date",
    "stop_loss", "target", "status", "closed_price", "closed_date", "notes",
})


def update_position(position_id: int, **fields) -> None:
    if not fields:
        return
    bad = set(fields) - _POSITION_COLUMNS
    if bad:
        raise ValueError(f"update_position: unknown column(s): {bad}")
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn = get_connection()
    try:
        conn.execute(f"UPDATE positions SET {cols} WHERE id = ?",
                     (*fields.values(), position_id))
        conn.commit()
    finally:
        conn.close()


def close_position(position_id: int, closed_price: float,
                    closed_date: str | None = None) -> None:
    update_position(
        position_id,
        status="closed",
        closed_price=closed_price,
        closed_date=closed_date or date.today().isoformat(),
    )


def get_open_positions() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT * FROM positions WHERE status = 'open' ORDER BY entry_date DESC", conn
        )
    finally:
        conn.close()


def get_closed_positions() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT * FROM positions WHERE status = 'closed' ORDER BY closed_date DESC", conn
        )
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Watchlist
# ──────────────────────────────────────────────────────────────────────────────

def add_watchlist_symbol(symbol: str, notes: str = "") -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO watchlist (symbol, added_date, notes) VALUES (?, ?, ?)",
            (symbol.upper(), date.today().isoformat(), notes),
        )
        conn.commit()
    finally:
        conn.close()


def get_symbol_notes(symbols=None) -> dict[str, str]:
    """{SYMBOL: note} for the given symbols, or every stored note when None.

    Returns a plain dict so a caller can `.get(sym, "")` without a second query
    per row — these are read once per table render, not once per cell.
    """
    conn = get_connection()
    try:
        if symbols is None:
            rows = conn.execute(
                "SELECT symbol, note FROM symbol_notes").fetchall()
        else:
            syms = [str(x).upper() for x in symbols]
            if not syms:
                return {}
            qs = ",".join("?" * len(syms))
            rows = conn.execute(
                f"SELECT symbol, note FROM symbol_notes WHERE symbol IN ({qs})",
                syms).fetchall()
        return {r[0]: (r[1] or "") for r in rows}
    finally:
        conn.close()


def set_symbol_note(symbol: str, note: str) -> None:
    """Write one symbol's note. Creates the row; blank note deletes it.

    Deleting on blank rather than storing "" keeps the table to symbols that
    actually carry a note, so `get_symbol_notes()` with no argument stays small
    and "has a note" is a row's existence rather than a string test.

    Unlike `update_watchlist_notes` this is NOT scoped to watchlist membership —
    that is the whole reason it exists. A note about a name you are not watching
    is still a note, and removing a name from the watchlist should not silently
    destroy what you wrote about it.
    """
    sym = str(symbol).upper()
    conn = get_connection()
    try:
        if not (note or "").strip():
            conn.execute("DELETE FROM symbol_notes WHERE symbol = ?", (sym,))
        else:
            conn.execute(
                "INSERT INTO symbol_notes (symbol, note, updated_at) "
                "VALUES (?, ?, ?) ON CONFLICT(symbol) DO UPDATE SET "
                "note = excluded.note, updated_at = excluded.updated_at",
                (sym, note, datetime.now().isoformat(timespec="seconds")),
            )
        conn.commit()
    finally:
        conn.close()


def migrate_watchlist_notes_to_symbol_notes() -> int:
    """One-way lift of existing `watchlist.notes` into `symbol_notes`.

    Idempotent and NON-destructive: it never overwrites a note already in
    `symbol_notes` (that one is newer by construction) and it leaves
    `watchlist.notes` in place. Dropping the old column would make a rollback
    lossy for no gain — the column simply stops being read.
    """
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT symbol, notes FROM watchlist "
            "WHERE notes IS NOT NULL AND TRIM(notes) <> ''").fetchall()
        moved = 0
        now = datetime.now().isoformat(timespec="seconds")
        for sym, note in rows:
            cur = conn.execute(
                "INSERT INTO symbol_notes (symbol, note, updated_at) "
                "VALUES (?, ?, ?) ON CONFLICT(symbol) DO NOTHING",
                (str(sym).upper(), note, now))
            moved += cur.rowcount
        conn.commit()
        return moved
    finally:
        conn.close()


def update_watchlist_notes(symbol: str, notes: str) -> int:
    """Edit ONLY the note on an existing watchlist row. Returns rows changed.

    Deliberately not `add_watchlist_symbol(symbol, notes)`: that is an
    INSERT OR REPLACE, so reusing it to edit a note would silently reset
    `added_date` to today — quietly rewriting when you started watching the name,
    which is a fact the row exists to carry.

    Returns 0 for a symbol not on the list rather than inserting one, so an edit
    can never create a row by accident.
    """
    conn = get_connection()
    try:
        cur = conn.execute(
            "UPDATE watchlist SET notes = ? WHERE symbol = ?",
            (notes or "", symbol.upper()),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def remove_watchlist_symbol(symbol: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol.upper(),))
        conn.commit()
    finally:
        conn.close()


def get_watchlist() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query("SELECT * FROM watchlist ORDER BY added_date DESC", conn)
    finally:
        conn.close()


def _ensure_watchlist_history(conn: sqlite3.Connection) -> None:
    """One row per stay on a list (SCD2): `removed_at` NULL means still on it.

    Kept by triggers, not by the add/remove functions, so every writer is
    covered. `INSERT OR REPLACE` on a name already listed fires only the INSERT
    trigger, which skips a name with an open stay: the first date survives.
    `list_id` 0 is the default `watchlist`. Names already on a list when this
    table first appears are opened from their stored date.
    """
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS watchlist_history (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            list_id    INTEGER NOT NULL DEFAULT 0,
            list_name  TEXT NOT NULL DEFAULT 'Watchlist',
            symbol     TEXT NOT NULL,
            added_at   TEXT NOT NULL,
            removed_at TEXT,
            source     TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_wlh_open
            ON watchlist_history(list_id, symbol) WHERE removed_at IS NULL;

        CREATE TRIGGER IF NOT EXISTS trg_wlh_add AFTER INSERT ON watchlist BEGIN
            INSERT INTO watchlist_history (symbol, added_at, source)
            SELECT NEW.symbol, datetime('now', 'localtime'), NEW.notes
            WHERE NOT EXISTS (SELECT 1 FROM watchlist_history WHERE list_id = 0
                              AND symbol = NEW.symbol AND removed_at IS NULL);
        END;
        CREATE TRIGGER IF NOT EXISTS trg_wlh_remove AFTER DELETE ON watchlist BEGIN
            UPDATE watchlist_history SET removed_at = datetime('now', 'localtime')
            WHERE list_id = 0 AND symbol = OLD.symbol AND removed_at IS NULL;
        END;
        CREATE TRIGGER IF NOT EXISTS trg_wlh_item_add AFTER INSERT ON watchlist_items BEGIN
            INSERT INTO watchlist_history (list_id, list_name, symbol, added_at)
            SELECT NEW.list_id,
                   COALESCE((SELECT name FROM watchlists WHERE id = NEW.list_id), '?'),
                   NEW.symbol, datetime('now', 'localtime')
            WHERE NOT EXISTS (SELECT 1 FROM watchlist_history WHERE list_id = NEW.list_id
                              AND symbol = NEW.symbol AND removed_at IS NULL);
        END;
        CREATE TRIGGER IF NOT EXISTS trg_wlh_item_remove AFTER DELETE ON watchlist_items BEGIN
            UPDATE watchlist_history SET removed_at = datetime('now', 'localtime')
            WHERE list_id = OLD.list_id AND symbol = OLD.symbol AND removed_at IS NULL;
        END;
        CREATE TRIGGER IF NOT EXISTS trg_wlh_rename AFTER UPDATE OF name ON watchlists BEGIN
            UPDATE watchlist_history SET list_name = NEW.name WHERE list_id = NEW.id;
        END;

        INSERT OR IGNORE INTO watchlist_history (symbol, added_at, source)
            SELECT symbol, added_date, notes FROM watchlist;
        INSERT OR IGNORE INTO watchlist_history (list_id, list_name, symbol, added_at)
            SELECT i.list_id, w.name, i.symbol, i.added_date
            FROM watchlist_items i JOIN watchlists w ON w.id = i.list_id;
    """)


def get_watchlist_history() -> pd.DataFrame:
    """Every stay on every list: those still on a list first, then newest first."""
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT list_name, symbol, added_at, removed_at, source FROM watchlist_history "
            "ORDER BY removed_at IS NOT NULL, COALESCE(removed_at, added_at) DESC, id DESC", conn)
    finally:
        conn.close()


def get_screener_hits(symbol: str) -> pd.DataFrame:
    """`run_date, screener, rank` for every stored screen that listed one stock."""
    s = symbol.strip().upper()
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        _ensure_hidden_treasures_table(conn)
        return pd.read_sql_query(
            "SELECT run_date, scanner_name AS screener, NULL AS rank "
            "FROM scanner_run_cache WHERE symbol = ? "
            "UNION ALL SELECT run_date, 'Opportunity Hub', rank "
            "FROM daily_opportunities WHERE symbol = ? "
            "UNION ALL SELECT run_date, 'Hidden Treasures', rank "
            "FROM hidden_treasures WHERE symbol = ? ORDER BY 1, 2", conn, params=(s, s, s))
    finally:
        conn.close()


def get_screener_runs() -> pd.DataFrame:
    """`run_date, screener` for every stored run that listed at least one stock.
    A run that found nothing stores no rows, so it is not here."""
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        _ensure_hidden_treasures_table(conn)
        return pd.read_sql_query(
            "SELECT DISTINCT run_date, scanner_name AS screener FROM scanner_run_cache "
            "UNION SELECT DISTINCT run_date, 'Opportunity Hub' FROM daily_opportunities "
            "UNION SELECT DISTINCT run_date, 'Hidden Treasures' FROM hidden_treasures", conn)
    finally:
        conn.close()


def get_screened_symbols() -> list[str]:
    """Every stock any stored screen has listed, A to Z."""
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        _ensure_hidden_treasures_table(conn)
        return [r[0] for r in conn.execute(
            "SELECT symbol FROM scanner_run_cache UNION SELECT symbol FROM daily_opportunities "
            "UNION SELECT symbol FROM hidden_treasures ORDER BY 1")]
    finally:
        conn.close()


# ── Named watchlists ─────────────────────────────────────────────────────────
# The default list is `watchlist` (above); these are the user-named extras.
# Names are unique ignoring case, so "Banks" and "banks" are one list.

WATCHLIST_NAME_MAX = 40


def _clean_list_name(name: str) -> str:
    n = " ".join(str(name or "").split())
    if not n:
        raise ValueError("List name is empty.")
    if len(n) > WATCHLIST_NAME_MAX:
        raise ValueError(f"List name is over {WATCHLIST_NAME_MAX} characters.")
    return n


def create_watchlist(name: str) -> int:
    """New named list; returns its id. ValueError on an empty or taken name."""
    n = _clean_list_name(name)
    conn = get_connection()
    try:
        cur = conn.execute("INSERT INTO watchlists (name, created_at) VALUES (?, ?)",
                           (n, datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        raise ValueError(f"A list named \"{n}\" already exists.") from None
    finally:
        conn.close()


def rename_watchlist(list_id: int, name: str) -> None:
    n = _clean_list_name(name)
    conn = get_connection()
    try:
        conn.execute("UPDATE watchlists SET name = ? WHERE id = ?", (n, int(list_id)))
        conn.commit()
    except sqlite3.IntegrityError:
        raise ValueError(f"A list named \"{n}\" already exists.") from None
    finally:
        conn.close()


def delete_watchlist(list_id: int) -> None:
    """Drop a named list and its members. The default list cannot be deleted
    this way — it is not in this table."""
    conn = get_connection()
    try:
        # Explicit, not ON DELETE CASCADE: sqlite only cascades with
        # PRAGMA foreign_keys on, which this module does not set.
        conn.execute("DELETE FROM watchlist_items WHERE list_id = ?", (int(list_id),))
        conn.execute("DELETE FROM watchlists WHERE id = ?", (int(list_id),))
        conn.commit()
    finally:
        conn.close()


def get_watchlists() -> pd.DataFrame:
    """`id, name, n` for every named list, oldest first."""
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT w.id, w.name, COUNT(i.symbol) AS n FROM watchlists w "
            "LEFT JOIN watchlist_items i ON i.list_id = w.id "
            "GROUP BY w.id ORDER BY w.id", conn)
    finally:
        conn.close()


def get_watchlist_items(list_id: int) -> list[str]:
    """Symbols on a named list, newest first."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT symbol FROM watchlist_items WHERE list_id = ? "
            "ORDER BY added_date DESC, rowid DESC", (int(list_id),)).fetchall()
        return [r["symbol"] for r in rows]
    finally:
        conn.close()


def add_watchlist_item(list_id: int, symbol: str) -> bool:
    """Add to a named list; False when it was already there (date kept)."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO watchlist_items (list_id, symbol, added_date) "
            "SELECT id, ?, ? FROM watchlists WHERE id = ?",
            (symbol.strip().upper(), date.today().isoformat(), int(list_id)))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def remove_watchlist_item(list_id: int, symbol: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM watchlist_items WHERE list_id = ? AND symbol = ?",
                     (int(list_id), symbol.strip().upper()))
        conn.commit()
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Alerts
# ──────────────────────────────────────────────────────────────────────────────

def add_alert(symbol: str, category: str, metric: str | None = None,
              operator: str | None = None, threshold: float | str | None = None,
              target_date: str | None = None, note: str = "") -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO alerts (symbol, category, metric, operator, threshold, "
            "target_date, note, active, created_date) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (symbol.upper(), category, metric, operator, threshold, target_date, note,
             datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_alerts(active_only: bool = True) -> pd.DataFrame:
    conn = get_connection()
    try:
        query = "SELECT * FROM alerts"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY created_date DESC"
        return pd.read_sql_query(query, conn)
    finally:
        conn.close()


def deactivate_alert(alert_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute("UPDATE alerts SET active = 0 WHERE id = ?", (alert_id,))
        conn.commit()
    finally:
        conn.close()


def mark_alert_triggered(alert_id: int, when: str | None = None) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE alerts SET last_triggered_date = ? WHERE id = ?",
            (when or datetime.now().isoformat(timespec="seconds"), alert_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_alert(alert_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
        conn.commit()
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Settings (key-value)
# ──────────────────────────────────────────────────────────────────────────────

def get_setting(key: str, default: str | None = None) -> str | None:
    conn = get_connection()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value)
        )
        conn.commit()
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Red-flag evaluation history (B-191)
# ──────────────────────────────────────────────────────────────────────────────

def save_red_flag_eval(rows: list[dict], run_date: str | None = None) -> int:
    """MERGE one quarter's red-flag evaluations into `red_flag_eval`.

    Each row: {symbol, flag_key, label, state, severity, source, detail,
    first_seen, duration_q, momentum, resolved}. One row per
    (run_date, symbol, flag_key) — UPSERT so re-running the same quarter is
    idempotent and never overwrites an earlier quarter's snapshot.
    Returns rows written.
    """
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        params = [
            (
                run_date,
                r["symbol"].upper(),
                r["flag_key"],
                r["label"],
                r["state"],
                r["severity"],
                r.get("source", ""),
                r.get("detail", ""),
                r.get("first_seen"),
                r.get("duration_q"),
                r.get("momentum"),
                1 if r.get("resolved") else 0,
                now,
            )
            for r in rows
        ]
        conn.executemany(
            "INSERT OR REPLACE INTO red_flag_eval "
            "(run_date, symbol, flag_key, label, state, severity, source, detail,"
            " first_seen, duration_q, momentum, resolved, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", params)
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def get_red_flag_history(symbol: str) -> list[dict]:
    """Full evaluation history for one symbol, newest run_date first."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "SELECT * FROM red_flag_eval WHERE symbol = ? "
            "ORDER BY run_date DESC, flag_key", (symbol.upper(),))
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_red_flag_latest(symbol: str, flag_key: str) -> dict | None:
    """The most recent evaluation row for one (symbol, flag_key)."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "SELECT * FROM red_flag_eval WHERE symbol = ? AND flag_key = ? "
            "ORDER BY run_date DESC LIMIT 1", (symbol.upper(), flag_key))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Scanner saved results
# ──────────────────────────────────────────────────────────────────────────────

def save_scanner_hit(symbol: str, scanner_name: str, pattern_type: str = "",
                     notes: str = "") -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO scanner_saved "
            "(symbol, scanner_name, pattern_type, notes, saved_date) VALUES (?, ?, ?, ?, ?)",
            (symbol.upper(), scanner_name, pattern_type, notes, date.today().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def remove_scanner_hit(symbol: str, scanner_name: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "DELETE FROM scanner_saved WHERE symbol = ? AND scanner_name = ?",
            (symbol.upper(), scanner_name),
        )
        conn.commit()
    finally:
        conn.close()


def get_saved_scanner_hits(scanner_name: str | None = None) -> pd.DataFrame:
    conn = get_connection()
    try:
        if scanner_name:
            return pd.read_sql_query(
                "SELECT * FROM scanner_saved WHERE scanner_name = ? ORDER BY saved_date DESC",
                conn, params=(scanner_name,),
            )
        return pd.read_sql_query(
            "SELECT * FROM scanner_saved ORDER BY saved_date DESC", conn
        )
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Daily Opportunity Hub shortlist
# ──────────────────────────────────────────────────────────────────────────────
def save_daily_opportunities(rows: list[dict], run_date: str | None = None) -> int:
    """Replace the shortlist for `run_date` and return the number of rows saved.

    Replace, not append: a re-run on the same day supersedes the earlier one
    rather than leaving two half-lists that later read as twenty picks.
    """
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        conn.execute("DELETE FROM daily_opportunities WHERE run_date = ?", (run_date,))
        for r in rows:
            conn.execute(
                """
                INSERT INTO daily_opportunities
                    (run_date, rank, symbol, score, overall_rating, confluence,
                     families, family_names, edge_points, risk_flags,
                     scanners, sector, industry, momentum, close, entry, stop,
                     target, market_regime, market_verdict, universe_size, notes,
                     created_at, model_version, plan_source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (run_date, r.get("rank"), r.get("symbol"), r.get("score"),
                 r.get("overall_rating"), r.get("confluence"),
                 r.get("families"), r.get("family_names"), r.get("edge_points"),
                 r.get("risk_flags"), r.get("scanners"),
                 r.get("sector"), r.get("industry"), r.get("momentum"),
                 r.get("close"), r.get("entry"), r.get("stop"), r.get("target"),
                 r.get("market_regime"), r.get("market_verdict"),
                 r.get("universe_size"), r.get("notes"), now,
                 r.get("model_version"), r.get("plan_source")),
            )
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def get_daily_opportunities(run_date: str | None = None) -> pd.DataFrame:
    """Shortlist for one date, or the whole history when `run_date` is None."""
    conn = get_connection()
    try:
        if run_date:
            return pd.read_sql_query(
                "SELECT * FROM daily_opportunities WHERE run_date = ? ORDER BY rank",
                conn, params=(run_date,),
            )
        return pd.read_sql_query(
            "SELECT * FROM daily_opportunities ORDER BY run_date DESC, rank", conn
        )
    finally:
        conn.close()


_UNIVERSE_COLS = ("rating", "minervini", "technofunda", "canslim", "canslim_n", "ew_conf",
                  "cs_near_high", "cs_volume", "cs_market", "cs_rs", "universe_rank",
                  "universe_size", "model_version")


def _sql_bool(v):
    return None if v is None else int(bool(v))


def save_universe_ratings(rows: list[dict], session_date: str, run_date: str) -> int:
    """Replace the universe ratings for `session_date`; returns rows saved."""
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        conn.execute("DELETE FROM universe_ratings WHERE session_date = ?", (session_date,))
        conn.executemany(
            f"INSERT INTO universe_ratings (run_date, session_date, symbol, "
            f"{', '.join(_UNIVERSE_COLS)}, created_at) "
            f"VALUES ({', '.join('?' * (len(_UNIVERSE_COLS) + 4))})",
            [(run_date, session_date, r["symbol"],
              *(_sql_bool(r.get(c)) if c.startswith("cs_") else r.get(c)
                for c in _UNIVERSE_COLS), now) for r in rows])
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def get_universe_ratings(session_date: str, symbols: list[str] | None = None) -> pd.DataFrame:
    """Universe ratings for one session (optionally only `symbols`); empty if none,
    including before the table exists (init_db runs with the next shortlist job)."""
    conn = get_connection()
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                            "AND name='universe_ratings'").fetchone():
            return pd.DataFrame(columns=["session_date", "symbol", *_UNIVERSE_COLS])
        q, params = "SELECT * FROM universe_ratings WHERE session_date = ?", [session_date]
        if symbols:
            q += f" AND symbol IN ({', '.join('?' * len(symbols))})"
            params += list(symbols)
        return pd.read_sql_query(q + " ORDER BY universe_rank, symbol", conn, params=params)
    finally:
        conn.close()


def get_opportunity_run_dates() -> list[str]:
    """Dates that have a stored shortlist, newest first."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "SELECT DISTINCT run_date FROM daily_opportunities ORDER BY run_date DESC")
        return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def save_opportunity_cards(cards: list[dict], run_date: str | None = None) -> int:
    """Replace the full per-card snapshots for `run_date`. Each item is
    {"symbol", "rank", "card_json"} — card_json already serialised by the caller
    (it owns the numpy/pandas coercion). Replace-on-rerun, mirroring the summary."""
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        conn.execute("DELETE FROM daily_opportunity_cards WHERE run_date = ?", (run_date,))
        for c in cards:
            conn.execute(
                "INSERT INTO daily_opportunity_cards "
                "(run_date, symbol, rank, card_json, created_at) VALUES (?,?,?,?,?)",
                (run_date, c["symbol"], c.get("rank"), c["card_json"], now))
        conn.commit()
        return len(cards)
    finally:
        conn.close()


def get_opportunity_cards(run_date: str | None = None) -> list[dict]:
    """[{symbol, rank, card_json}] for a run date, rank order. Empty if none."""
    run_date = run_date or date.today().isoformat()
    conn = get_connection()
    try:
        cur = conn.execute(
            "SELECT symbol, rank, card_json FROM daily_opportunity_cards "
            "WHERE run_date = ? ORDER BY rank", (run_date,))
        return [{"symbol": s, "rank": r, "card_json": j} for s, r, j in cur.fetchall()]
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Scanner run cache
# ──────────────────────────────────────────────────────────────────────────────
# Stores the full card list from every scanner run so the user can reload
# yesterday's (or today's) results without re-fetching OHLCV data. One row per
# symbol per (scanner_name, run_date); the complete card dict is serialised as
# JSON so no schema migration is needed when scanner fields evolve.

def _ensure_scanner_cache_table(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS scanner_run_cache (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            run_date      TEXT    NOT NULL,
            scanner_name  TEXT    NOT NULL,
            symbol        TEXT    NOT NULL,
            card_json     TEXT    NOT NULL,
            created_at    TEXT    NOT NULL,
            UNIQUE(run_date, scanner_name, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_src_scanner_date
            ON scanner_run_cache(scanner_name, run_date);
        CREATE INDEX IF NOT EXISTS idx_src_symbol
            ON scanner_run_cache(symbol, run_date);
    """)


def save_scanner_run(scanner_name: str, cards: list[dict],
                     run_date: str | None = None) -> int:
    """Persist a complete scanner result list.  Replaces any prior run for the
    same (scanner_name, run_date) pair so a re-run always reflects the latest
    data rather than appending stale rows."""
    import json as _json
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        conn.execute(
            "DELETE FROM scanner_run_cache WHERE run_date = ? AND scanner_name = ?",
            (run_date, scanner_name),
        )
        for card in cards:
            sym = card.get("symbol", "")
            conn.execute(
                "INSERT OR REPLACE INTO scanner_run_cache "
                "(run_date, scanner_name, symbol, card_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (run_date, scanner_name, sym.upper(), _json.dumps(card), now),
            )
        conn.commit()
        return len(cards)
    finally:
        conn.close()


def get_scanner_run(scanner_name: str, run_date: str) -> list[dict]:
    """Restore a cached scanner run.  Returns [] if nothing is stored."""
    import json as _json
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        rows = conn.execute(
            "SELECT card_json FROM scanner_run_cache "
            "WHERE scanner_name = ? AND run_date = ? ORDER BY id",
            (scanner_name, run_date),
        ).fetchall()
        return [_json.loads(r[0]) for r in rows]
    finally:
        conn.close()


def get_scanner_run_dates(scanner_name: str) -> list[str]:
    """Dates (newest first) that have a stored run for this scanner."""
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        rows = conn.execute(
            "SELECT DISTINCT run_date FROM scanner_run_cache "
            "WHERE scanner_name = ? ORDER BY run_date DESC",
            (scanner_name,),
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def get_latest_scanner_run() -> tuple[str, str, list[dict]]:
    """Return (scanner_name, run_date, cards) for the most recent cached run
    across ALL scanners.  Returns ('', '', []) when the cache is empty."""
    import json as _json
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        row = conn.execute(
            "SELECT scanner_name, run_date FROM scanner_run_cache "
            "ORDER BY run_date DESC, id DESC LIMIT 1",
        ).fetchone()
        if not row:
            return ("", "", [])
        name, date = row
        cards = conn.execute(
            "SELECT card_json FROM scanner_run_cache "
            "WHERE scanner_name = ? AND run_date = ? ORDER BY id",
            (name, date),
        ).fetchall()
        return (name, date, [_json.loads(r[0]) for r in cards])
    finally:
        conn.close()


def get_symbol_patterns(symbol: str, run_date: str | None = None) -> list[str]:
    """Return distinct pattern_type strings detected for *symbol* on *run_date*.

    When *run_date* is None the latest date in the cache is used.  Searches
    across ALL scanners so the card shows every pattern, not just the one the
    left panel loaded.
    """
    import json as _json
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        if run_date is None:
            row = conn.execute(
                "SELECT MAX(run_date) FROM scanner_run_cache"
            ).fetchone()
            if not row or not row[0]:
                return []
            run_date = row[0]
        rows = conn.execute(
            "SELECT card_json FROM scanner_run_cache "
            "WHERE symbol = ? AND run_date = ?",
            (symbol.upper(), run_date),
        ).fetchall()
        seen: set[str] = set()
        out: list[str] = []
        for (blob,) in rows:
            pt = _json.loads(blob).get("pattern_type", "")
            if pt and pt not in seen:
                seen.add(pt)
                out.append(pt)
        return out
    finally:
        conn.close()


def delete_scanner_run(scanner_name: str, run_date: str) -> None:
    """Remove a single cached run (e.g. to force a fresh fetch)."""
    conn = get_connection()
    try:
        _ensure_scanner_cache_table(conn)
        conn.execute(
            "DELETE FROM scanner_run_cache WHERE scanner_name = ? AND run_date = ?",
            (scanner_name, run_date),
        )
        conn.commit()
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Hidden Treasures — historical scan fact table
# ──────────────────────────────────────────────────────────────────────────────
# One row per (run_date, symbol). Stores the conviction score, ownership deltas,
# quality overlay, and the full card JSON so any past scan reproduces exactly.
# Analogous to daily_opportunities but for the small/micro-cap discovery lane.

def _ensure_hidden_treasures_table(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS hidden_treasures (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            run_date         TEXT    NOT NULL,
            symbol           TEXT    NOT NULL,
            name             TEXT,
            rank             INTEGER,
            score            REAL,
            inst_delta       REAL,
            promoter_delta   REAL,
            pledge_pct       REAL,
            pledge_flag      INTEGER DEFAULT 0,
            roce             REAL,
            opm              REAL,
            debt_to_equity   REAL,
            market_cap_cr    REAL,
            universe_kind    TEXT,
            universe_size    INTEGER,
            index_source     TEXT,
            card_json        TEXT    NOT NULL,
            created_at       TEXT    NOT NULL,
            UNIQUE(run_date, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_ht_date
            ON hidden_treasures(run_date);
        CREATE INDEX IF NOT EXISTS idx_ht_symbol
            ON hidden_treasures(symbol);
    """)
    # Code that produced the run (model_version.py) — the audit's before/after key.
    _add_missing_columns(conn, "hidden_treasures", {"model_version": "TEXT"})


def save_hidden_treasures_run(hits: list[dict], universe_kind: str = "both",
                              universe_size: int = 0,
                              run_date: str | None = None,
                              model_version: str | None = None) -> int:
    """Persist a Hidden Treasures discovery run. Replaces any prior run for the
    same run_date so a re-run reflects the latest data. `model_version`
    defaults to the current git sha."""
    import json as _json
    import model_version as _mv
    model_version = model_version or _mv.git_sha()
    run_date = run_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    try:
        _ensure_hidden_treasures_table(conn)
        conn.execute("DELETE FROM hidden_treasures WHERE run_date = ?", (run_date,))
        for rank, h in enumerate(hits, 1):
            q = h.get("quality") or {}
            conn.execute(
                """
                INSERT INTO hidden_treasures
                    (run_date, symbol, name, rank, score, inst_delta,
                     promoter_delta, pledge_pct, pledge_flag,
                     roce, opm, debt_to_equity, market_cap_cr,
                     universe_kind, universe_size, index_source,
                     card_json, created_at, model_version)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (run_date, h.get("symbol"), h.get("name"), rank,
                 h.get("score"), h.get("inst_delta"),
                 h.get("promoter_delta"), h.get("pledge_pct"),
                 1 if h.get("pledge_flag") else 0,
                 q.get("roce"), q.get("opm"), q.get("debt_to_equity"),
                 q.get("market_cap_cr"),
                 universe_kind, universe_size, h.get("index"),
                 _json.dumps(h), now, model_version),
            )
        conn.commit()
        return len(hits)
    finally:
        conn.close()


def get_hidden_treasures_run(run_date: str) -> list[dict]:
    """Restore a cached Hidden Treasures run. Returns [] if nothing stored."""
    import json as _json
    conn = get_connection()
    try:
        _ensure_hidden_treasures_table(conn)
        rows = conn.execute(
            "SELECT card_json FROM hidden_treasures "
            "WHERE run_date = ? ORDER BY rank",
            (run_date,),
        ).fetchall()
        return [_json.loads(r[0]) for r in rows]
    finally:
        conn.close()


def get_hidden_treasures_dates() -> list[str]:
    """Dates (newest first) that have a stored Hidden Treasures run."""
    conn = get_connection()
    try:
        _ensure_hidden_treasures_table(conn)
        rows = conn.execute(
            "SELECT DISTINCT run_date FROM hidden_treasures ORDER BY run_date DESC"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def save_hidden_treasures_meta(run_date: str, meta: dict) -> None:
    """Run-level facts for a stored Hidden Treasures run: universe kind and
    size, how many names were cached / scanned, whether the veto ran and what
    it removed, and whether the run was scheduled or manual. The fact table
    holds cards only, so without this a restored run could not say which
    universe it covers. Kept in `settings` (one JSON value per run date), so
    no schema change is needed."""
    import json as _json
    set_setting(f"ht_run_meta:{run_date}", _json.dumps(meta, default=str))


def get_hidden_treasures_meta(run_date: str) -> dict:
    """Meta saved by save_hidden_treasures_meta. Runs stored before it existed
    fall back to the universe kind / size the fact table recorded per row (no
    scanned / cached / veto facts for those); {} when the date has no run."""
    import json as _json
    raw = get_setting(f"ht_run_meta:{run_date}")
    try:
        meta = _json.loads(raw) if raw else {}
    except ValueError:
        meta = {}
    if meta:
        return meta
    conn = get_connection()
    try:
        _ensure_hidden_treasures_table(conn)
        row = conn.execute(
            "SELECT universe_kind, MAX(universe_size) FROM hidden_treasures "
            "WHERE run_date = ? GROUP BY universe_kind ORDER BY COUNT(*) DESC LIMIT 1",
            (run_date,)).fetchone()
    finally:
        conn.close()
    if not row:
        return {}
    out = {}
    if row[0]:
        out["universe_kind"] = row[0]
    if row[1]:
        out["universe"] = int(row[1])
    return out


def get_hidden_treasures_history(symbol: str) -> pd.DataFrame:
    """All historical Hidden Treasures appearances for a symbol, newest first."""
    conn = get_connection()
    try:
        _ensure_hidden_treasures_table(conn)
        return pd.read_sql_query(
            "SELECT run_date, rank, score, inst_delta, promoter_delta, "
            "pledge_pct, roce, opm, debt_to_equity, market_cap_cr "
            "FROM hidden_treasures WHERE symbol = ? ORDER BY run_date DESC",
            conn, params=(symbol.upper(),),
        )
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Equity snapshots (B-110) — the RECORDED half of the equity curve.
# One row per trading day, written after the close by equity_snapshot.py.
# `capital` is stored per row because the total_capital setting has no history
# of its own; without it a withdrawal reads as a drawdown. See equity_curve.py.
# ──────────────────────────────────────────────────────────────────────────────

def _ensure_equity_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS equity_snapshots (
            date        TEXT PRIMARY KEY,
            equity      REAL NOT NULL,
            capital     REAL NOT NULL,
            deployed    REAL,
            realised    REAL,
            unrealised  REAL,
            open_risk   REAL,
            n_open      INTEGER,
            unpriced    INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL
        );
    """)


def save_equity_snapshot(row: dict) -> None:
    """Upsert one day's snapshot. A re-run on the same date replaces it."""
    conn = get_connection()
    try:
        _ensure_equity_snapshots_table(conn)
        conn.execute(
            "INSERT OR REPLACE INTO equity_snapshots (date, equity, capital,"
            " deployed, realised, unrealised, open_risk, n_open, unpriced,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row["date"], float(row["equity"]), float(row["capital"]),
             row.get("deployed"), row.get("realised"), row.get("unrealised"),
             row.get("open_risk"), int(row.get("n_open") or 0),
             int(row.get("unpriced") or 0),
             datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()


def get_equity_snapshots() -> pd.DataFrame:
    conn = get_connection()
    try:
        _ensure_equity_snapshots_table(conn)
        return pd.read_sql_query(
            "SELECT * FROM equity_snapshots ORDER BY date", conn)
    finally:
        conn.close()


def get_all_positions() -> pd.DataFrame:
    """Open AND closed positions — the input to the equity reconstruction."""
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT * FROM positions ORDER BY entry_date", conn)
    finally:
        conn.close()


init_db()

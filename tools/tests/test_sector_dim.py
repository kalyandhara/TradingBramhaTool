"""Tests for the sector_dim SCD2 invariants (module under test: tools/portfolio_db.py).

Follows the tmp_path sqlite DB per test pattern from tools/test_sector_map.py:
each test gets its own DB, portfolio_db.DB_PATH is monkeypatched, the module is
reloaded, and init_db() creates the schema. Sector_dim rows are seeded via direct
SQL INSERT — nothing touches the network and nothing touches the desk's own DB.

Pins the SCD2 invariants:
  * new listing -> version 1, is_current=1, listed_status='LISTED', effective_to IS NULL
  * reclassification -> close old version, insert version+1
  * delisting -> soft-delete (listed_status='DELISTED', is_current=0, effective_to set)
  * temporal as-of: date falls within [effective_from, effective_to)
  * exactly one current row per (symbol, exchange)
  * get_newly_listed / get_delisted / get_reclassifications return correct rows
"""

import importlib
import sys
from pathlib import Path

import pytest

# Ensure tools/ (sibling of this tests/ package) is importable so `portfolio_db`
# resolves no matter which import mode pytest uses for a tests/ subdirectory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """A real sqlite file, per test, so nothing touches the desk's own DB."""
    import portfolio_db as pdb
    importlib.reload(pdb)
    monkeypatch.setattr(pdb, "DB_PATH", tmp_path / "t.db")
    pdb.init_db()
    return pdb


def _seed_version(conn, symbol, exchange, sector, version, effective_from,
                  effective_to=None, is_current=1, listed_status="LISTED",
                  name=None, isin=None, industry=None, source="nse",
                  run_date=None, created_at=None):
    import datetime as _dt
    now = created_at or _dt.datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO sector_dim "
        "(symbol, exchange, name, isin, sector, industry, effective_from, "
        "effective_to, is_current, listed_status, source, run_date, version, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (symbol, exchange, name, isin, sector, industry, effective_from,
         effective_to, is_current, listed_status, source,
         run_date or effective_from, version, now))


def test_insert_new_listing_version_1(db):
    conn = db.get_connection()
    try:
        _seed_version(conn, "RELIANCE", "NSE", "Oil Gas & Consumable Fuels", 1,
                      "2026-01-01")
        conn.commit()
    finally:
        conn.close()

    assert db.get_current_sector("RELIANCE") == "Oil Gas & Consumable Fuels"
    row = db.get_current_map()[("RELIANCE", "NSE")]
    assert row["version"] == 1
    assert row["is_current"] == 1
    assert row["listed_status"] == "LISTED"
    assert row["effective_to"] is None


def test_close_on_reclassification(db):
    conn = db.get_connection()
    try:
        _seed_version(conn, "RELIANCE", "NSE", "Energy", 1, "2026-01-01")
        _seed_version(conn, "RELIANCE", "NSE", "Financial Services", 2,
                      "2026-07-01")
        conn.execute(
            "UPDATE sector_dim SET effective_to='2026-06-30', is_current=0 "
            "WHERE symbol='RELIANCE' AND exchange='NSE' AND version=1 AND is_current=1")
        conn.commit()
    finally:
        conn.close()

    assert db.get_current_sector("RELIANCE") == "Financial Services"
    hist = db.get_history("RELIANCE", "NSE")
    assert [r["sector"] for r in hist] == ["Financial Services", "Energy"]
    assert [r["version"] for r in hist] == [2, 1]
    cur = db.get_current_map()
    assert sum(1 for r in cur.values() if r["symbol"] == "RELIANCE") == 1


def test_soft_delete_on_delist(db):
    conn = db.get_connection()
    try:
        _seed_version(conn, "DELISTEDCO", "NSE", "Energy", 1, "2026-01-01")
        conn.execute(
            "UPDATE sector_dim SET effective_to='2026-06-30', is_current=0, "
            "listed_status='DELISTED' WHERE symbol='DELISTEDCO' AND exchange='NSE' "
            "AND version=1 AND is_current=1")
        conn.commit()
    finally:
        conn.close()

    assert db.get_current_sector("DELISTEDCO") is None
    delisted = db.get_delisted("2026-01-01")
    assert any(r["symbol"] == "DELISTEDCO" for r in delisted)
    hist = db.get_history("DELISTEDCO", "NSE")
    assert len(hist) == 1
    assert hist[0]["listed_status"] == "DELISTED"


def test_temporal_as_of_boundary(db):
    conn = db.get_connection()
    try:
        _seed_version(conn, "RELIANCE", "NSE", "Energy", 1, "2026-08-01")
        _seed_version(conn, "RELIANCE", "NSE", "Financial Services", 2,
                      "2026-09-01")
        conn.execute(
            "UPDATE sector_dim SET effective_to='2026-08-31', is_current=0 "
            "WHERE symbol='RELIANCE' AND exchange='NSE' AND version=1 AND is_current=1")
        conn.commit()
    finally:
        conn.close()

    assert db.get_sector_as_of("RELIANCE", "NSE", "2026-07-31") is None
    assert db.get_sector_as_of("RELIANCE", "NSE", "2026-08-01") == "Energy"
    assert db.get_sector_as_of("RELIANCE", "NSE", "2026-08-31") == "Energy"
    assert db.get_sector_as_of("RELIANCE", "NSE", "2026-09-01") == "Financial Services"
    assert db.get_sector_as_of("RELIANCE", "NSE", "2026-09-30") == "Financial Services"


def test_unique_current_row_invariant(db):
    conn = db.get_connection()
    try:
        for sym in ("AAA", "BBB", "CCC"):
            _seed_version(conn, sym, "NSE", "Energy", 1, "2026-01-01")
            _seed_version(conn, sym, "NSE", "Financial Services", 2, "2026-07-01")
            conn.execute(
                "UPDATE sector_dim SET effective_to='2026-06-30', is_current=0 "
                f"WHERE symbol='{sym}' AND exchange='NSE' AND version=1 AND is_current=1")
        dupes = conn.execute(
            "SELECT symbol, exchange, COUNT(*) c FROM sector_dim "
            "WHERE is_current = 1 AND effective_to IS NULL "
            "GROUP BY symbol, exchange HAVING c > 1").fetchall()
        conn.commit()
    finally:
        conn.close()

    assert dupes == []
    assert len(db.get_current_map()) == 3


def test_get_newly_listed_get_delisted_get_reclassifications(db):
    conn = db.get_connection()
    try:
        # newly listed (version 1) in the window
        _seed_version(conn, "NEW1", "NSE", "Energy", 1, "2026-08-01")
        _seed_version(conn, "NEW2", "NSE", "Energy", 1, "2026-09-01")
        # reclassification: version 1 -> version 2 with a sector change
        _seed_version(conn, "RECLA", "NSE", "Energy", 1, "2026-01-01")
        _seed_version(conn, "RECLA", "NSE", "Financial Services", 2, "2026-07-01")
        conn.execute(
            "UPDATE sector_dim SET effective_to='2026-06-30', is_current=0 "
            "WHERE symbol='RECLA' AND exchange='NSE' AND version=1 AND is_current=1")
        # delisting
        _seed_version(conn, "DELISTEDCO", "NSE", "Energy", 1, "2026-02-01")
        conn.execute(
            "UPDATE sector_dim SET effective_to='2026-05-31', is_current=0, "
            "listed_status='DELISTED' WHERE symbol='DELISTEDCO' AND exchange='NSE' "
            "AND version=1 AND is_current=1")
        conn.commit()
    finally:
        conn.close()

    newly = {r["symbol"] for r in db.get_newly_listed("2026-08-01")}
    assert newly == {"NEW1", "NEW2"}
    assert all(r["version"] == 1 for r in db.get_newly_listed("2026-08-01"))

    delisted = {r["symbol"] for r in db.get_delisted("2026-01-01")}
    assert "DELISTEDCO" in delisted

    rec = db.get_reclassifications("2026-01-01", "2026-12-31")
    assert {r["symbol"] for r in rec} == {"RECLA"}
    assert all(r["previous_sector"] == "Energy" and r["sector"] == "Financial Services"
               for r in rec)

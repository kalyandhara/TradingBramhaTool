"""Tests for preopen_store — the preopen.db ledger (tmp_path DBs only)."""
import os
import sys
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preopen import AuctionRow, adjust  # noqa: E402
from preopen_outcomes import Outcome  # noqa: E402
import preopen_store as ps  # noqa: E402


@dataclass(frozen=True)
class _Reason:  # stands in for preopen_reasons.ReasonRow (Task 4); the store reads attributes
    symbol: str
    tier: str
    bucket: str | None
    text: str
    source_ref: str
    url: str | None = None
    derivation: str = "rule:test"
    confidence: str = "high"
    later_today: bool = False
    is_primary: bool = False


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "preopen.db"
    ps.init_db(p)
    return p


def _row(sym, iep=103.0, prev=100.0, updated="2026-11-30 09:08:16"):
    return AuctionRow(symbol=sym, series="EQ", prev_close=prev, iep=iep,
                      gap_pct=(iep / prev - 1) * 100, final_qty=1000, auction_value=iep * 1000,
                      buy_qty=1, sell_qty=1, mcap=None,
                      updated_at=datetime.strptime(updated, "%Y-%m-%d %H:%M:%S") if updated else None)


CAP = datetime(2026, 11, 30, 10, 0)


def test_trade_date_comes_from_feed_not_clock(db):
    d, n = ps.save_snapshot(adjust([_row("A", updated="2026-11-27 09:08:30")], {}), {"A"},
                            captured_at=datetime(2026, 11, 30, 10, 0), db_path=db)
    assert d == "2026-11-27" and n == 1 and ps.trade_dates(db) == ["2026-11-27"]


def test_rows_without_updated_at_are_skipped_and_empty_returns_none(db):
    assert ps.save_snapshot(adjust([_row("A", updated=None)], {}), set(), captured_at=CAP, db_path=db) == (None, 0)


def test_before_0908_is_provisional(db):
    d, _ = ps.save_snapshot(adjust([_row("A", updated="2026-11-30 09:05:00")], {}), set(), captured_at=CAP, db_path=db)
    assert bool(ps.load_card(d, db_path=db).provisional.iloc[0])


def test_final_snapshot_not_overwritten_by_provisional(db):
    ps.save_snapshot(adjust([_row("A", iep=100.0)], {}), set(), captured_at=CAP, db_path=db)
    ps.save_snapshot(adjust([_row("A", iep=90.0, updated="2026-11-30 09:05:00")], {}), set(), captured_at=CAP, db_path=db)
    assert ps.load_card("2026-11-30", db_path=db).iep.iloc[0] == 100.0


def test_rerun_replaces_not_duplicates(db):
    for iep in (101.0, 102.0):
        ps.save_snapshot(adjust([_row("A", iep=iep)], {}), set(), captured_at=CAP, db_path=db)
    card = ps.load_card("2026-11-30", db_path=db)
    assert len(card) == 1 and card.iep.iloc[0] == 102.0


def test_fo_flag_from_fo_set(db):
    ps.save_snapshot(adjust([_row("A"), _row("B")], {}), {"A"}, captured_at=CAP, db_path=db)
    card = ps.load_card("2026-11-30", db_path=db)
    assert dict(zip(card.symbol, card.fo.astype(bool))) == {"A": True, "B": False}


def test_load_card_left_joins_reason_and_outcome(db):
    ps.save_snapshot(adjust([_row("A"), _row("B")], {}), set(), captured_at=CAP, db_path=db)
    ps.save_reasons("2026-11-30", [_Reason("A", "T1", "ORDER_WIN", "Order win", "k1", is_primary=True),
                                   _Reason("A", "T2", None, "cluster", "k2")], db_path=db)
    card = ps.load_card("2026-11-30", db_path=db).set_index("symbol")
    assert len(card) == 2
    assert card.loc["A", "reason_tier"] == "T1" and card.loc["A", "reason_text"] == "Order win"
    assert pd.isna(card.loc["B", "reason_tier"]) and pd.isna(card.loc["A", "held"])


def test_save_reasons_replaces_the_day(db):
    ps.save_reasons("2026-11-30", [_Reason("A", "T1", "ORDER_WIN", "x", "k1")], db_path=db)
    ps.save_reasons("2026-11-30", [_Reason("A", "T2", None, "y", "k2")], db_path=db)
    assert list(ps.load_reasons("2026-11-30", db_path=db).tier) == ["T2"]


def test_outcomes_join_and_missing_dates(db):
    ps.save_snapshot(adjust([_row("A", updated="2026-11-27 09:08:00")], {}), set(), captured_at=CAP, db_path=db)
    ps.save_snapshot(adjust([_row("A")], {}), set(), captured_at=CAP, db_path=db)
    ps.save_outcomes("2026-11-27", [Outcome("A", 103, 105, 101, 104, 0.0, 0.97, False, True)], db_path=db)
    assert ps.dates_missing_outcomes(db_path=db) == ["2026-11-30"]
    assert bool(ps.load_card("2026-11-27", db_path=db).held.iloc[0]) is True


def test_bhav_history_and_to_avg(db):
    for d in range(1, 13):
        ps.save_bhav(f"2026-11-{d:02d}", pd.DataFrame({"symbol": ["A"], "turnover": [2e7]}), db_path=db)
    ps.save_snapshot(adjust([_row("A")], {}), set(), captured_at=CAP, db_path=db)
    assert ps.bhav_dates(db_path=db)[0] == "2026-11-12"
    assert ps.load_card("2026-11-30", db_path=db).to_avg.iloc[0] == pytest.approx(2e7)


def test_connections_are_closed_so_the_file_can_be_removed(db):
    ps.save_snapshot(adjust([_row("A")], {}), set(), captured_at=CAP, db_path=db)
    ps.load_card("2026-11-30", db_path=db)
    ps.last_run(db_path=db)
    os.remove(db)                      # WinError 32 if any connection is still open
    assert not db.exists()


def test_runs_log(db):
    ps.log_run("2026-11-30", n_rows=5, n_card=2, error=None, run_at=CAP, db_path=db)
    assert ps.last_run(db_path=db)["n_card"] == 2

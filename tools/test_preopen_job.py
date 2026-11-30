"""Tests for preopen_job — the daily capture → adjust → reasons → outcomes run.

Every network call is injected through `Deps`; fixtures are the real 30-Nov-2026
pre-open payload and filings window. DBs live in tmp_path."""
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preopen_job as job  # noqa: E402
import preopen_store as ps  # noqa: E402
from preopen import parse_preopen  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
PRE = json.loads((FIX / "preopen_all_sample.json").read_text(encoding="utf-8"))
FILINGS = json.loads((FIX / "filings_window_sample.json").read_text(encoding="utf-8"))["rows"]
TD = date(2026, 11, 30)


def _bhav_frame(day):
    rows = parse_preopen(PRE)
    return pd.DataFrame({"symbol": [r.symbol for r in rows], "turnover": [1e7] * len(rows),
                         "open": [r.iep or 100.0 for r in rows], "high": [(r.iep or 100.0) * 1.02 for r in rows],
                         "low": [(r.iep or 100.0) * 0.99 for r in rows], "close": [(r.iep or 100.0) * 1.01 for r in rows],
                         "trade_date": [day.isoformat()] * len(rows)})


def _deps(*, all_err=None, fo_err=None, bhav=lambda d: None, calls=None):
    calls = calls if calls is not None else {}

    def fetch_preopen(key):
        if key == "ALL":
            return ([], all_err) if all_err else (parse_preopen(PRE), None)
        return ([], fo_err) if fo_err else ([r for r in parse_preopen(PRE) if r.symbol == "ZETWERK"], None)

    def fetch_filings(days, today):
        calls["filings"] = (days, today)
        return FILINGS

    return job.Deps(fetch_preopen=fetch_preopen, fetch_ex_date=lambda d: ([], None),
                    fetch_filings=fetch_filings, fetch_deals_for=lambda d: ([], None),
                    fetch_bhav=bhav, sector_lookup=lambda syms: {})


@pytest.fixture
def db(tmp_path):
    return tmp_path / "preopen.db"


def test_job_exits_2_and_saves_nothing_on_fetch_error(db, monkeypatch, capsys):
    res = job.run(deps=_deps(all_err="403"), db_path=db)
    assert res["error"] and "403" in res["error"] and res["written"] == 0
    assert ps.trade_dates(db) == []
    monkeypatch.setattr(job, "DB_PATH", db)
    monkeypatch.setattr(job, "_default_deps", lambda: _deps(all_err="403"))
    assert job.main([]) == 2


def test_fo_failure_still_saves_all(db):
    res = job.run(deps=_deps(fo_err="FO down"), db_path=db)
    assert res["written"] == 4 and "FO down" in (res["error"] or "")


def test_trade_date_and_window_use_feed_date(db):
    calls = {}
    res = job.run(now=datetime(2026, 11, 29, 23, 0), deps=_deps(calls=calls), db_path=db)
    assert res["trade_date"] == "2026-11-30"
    assert calls["filings"][1] == TD and calls["filings"][0] == 4      # Fri 27 → Mon 30


def test_every_card_row_has_exactly_one_primary_reason(db):
    res = job.run(deps=_deps(), db_path=db)
    r = ps.load_reasons("2026-11-30", db_path=db)
    prim = r[r.is_primary == 1]
    assert res["n_card"] >= 1 and prim.symbol.is_unique and len(prim) == res["n_card"]


def test_job_backfills_missing_outcomes(db):
    first = job.run(deps=_deps(bhav=lambda d: None), db_path=db)
    assert first["outcomes_filled"] == [] and ps.dates_missing_outcomes(db_path=db) == ["2026-11-30"]
    second = job.run(deps=_deps(bhav=lambda d: _bhav_frame(d) if d == TD else None), db_path=db)
    assert second["outcomes_filled"] == ["2026-11-30"]
    card = ps.load_card("2026-11-30", db_path=db).set_index("symbol")
    assert card.loc["ZETWERK", "close"] == pytest.approx(198.81 * 1.01)


def test_capture_only_skips_bhav(db):
    def boom(d):
        raise AssertionError("capture_only must not fetch bhavcopy")
    res = job.capture_only(deps=_deps(bhav=boom), db_path=db)
    assert res["written"] == 4 and res["error"] is None


def test_scheduler_has_preopen_daily_at_10_local():
    import scheduler_core as sch
    j = sch.JOBS["preopen_daily"]
    assert j.kind == "daily" and j.default_time == "10:00" and "preopen_job.py" in j.command


def test_main_dry_run_saves_nothing(db, monkeypatch):
    monkeypatch.setattr(job, "DB_PATH", db)
    monkeypatch.setattr(job, "_default_deps", lambda: _deps())
    assert job.main(["--dry-run"]) == 0
    assert not db.exists() or ps.trade_dates(db) == []

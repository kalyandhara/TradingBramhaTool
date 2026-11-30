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


def _deps(*, all_err=None, fo_err=None, bhav=lambda d: None, calls=None, ex_date=None,
          filings=None, rows_fn=None):
    calls = calls if calls is not None else {}

    def fetch_preopen(key):
        rows = parse_preopen(PRE)
        if rows_fn:
            rows = rows_fn(rows)
        if key == "ALL":
            return ([], all_err) if all_err else (rows, None)
        return ([], fo_err) if fo_err else ([r for r in rows if r.symbol == "ZETWERK"], None)

    def fetch_filings(days, today):
        calls["filings"] = (days, today)
        return FILINGS if filings is None else filings

    def fetch_deals_for(d):
        calls["deals_day"] = d
        return [], None

    return job.Deps(fetch_preopen=fetch_preopen, fetch_ex_date=ex_date or (lambda d: ([], None)),
                    fetch_filings=fetch_filings, fetch_deals_for=fetch_deals_for,
                    fetch_bhav=bhav, sector_lookup=lambda syms: {})


INTERARCH_SPLIT = [{"symbol": "INTERARCH", "subject":
                    "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"}]


def _small_bhav(day):
    return pd.DataFrame({"symbol": ["X"], "turnover": [1e7], "open": [1.0], "high": [1.0],
                         "low": [1.0], "close": [1.0], "trade_date": [day.isoformat()]})


# ── Final-review fixes (Important 1–4) ────────────────────────────────────────

def test_prev_session_is_fetched_when_missing_from_store(db):
    """Store holds 26-Nov but not 27-Nov (machine off / bhav late): prev must be 27-Nov."""
    ps.save_bhav("2026-11-26", _small_bhav(date(2026, 11, 26)), db_path=db)
    calls = {}
    job.run(deps=_deps(calls=calls, bhav=lambda d: _small_bhav(d) if d == date(2026, 11, 27) else None),
            db_path=db)
    assert calls["filings"][0] == 4 and calls["deals_day"] == date(2026, 11, 27)


def test_prev_session_skips_a_holiday(db):
    """Tuesday 01-Dec after a Monday 30-Nov holiday: prev is Friday 27-Nov, not the holiday."""
    from dataclasses import replace
    tue = lambda rows: [replace(r, updated_at=r.updated_at.replace(day=1, month=12)) if r.updated_at else r
                        for r in rows]
    calls = {}
    job.capture_only(deps=_deps(calls=calls, rows_fn=tue,
                                bhav=lambda d: _small_bhav(d) if d == date(2026, 11, 27) else None),
                     db_path=db)
    assert calls["deals_day"] == date(2026, 11, 27) and calls["filings"][0] == 5


def test_window_ends_at_the_earliest_auction_stamp(db):
    """Rows stamped 09:08:16 and 09:08:30; a filing at 09:08:20 is after the auction."""
    from dataclasses import replace
    def stamps(rows):
        out = []
        for r in rows:
            if r.updated_at:
                s = 16 if r.symbol == "ZETWERK" else 30
                r = replace(r, updated_at=r.updated_at.replace(second=s))
            out.append(r)
        return out
    late = [{"symbol": "ZETWERK", "company": "Zetwerk", "when": "30-Nov-2026 09:08:20",
             "category": "Bagging/Receiving of orders/contracts", "text": "Order received", "pdf": "", "industry": ""}]
    job.run(deps=_deps(rows_fn=stamps, filings=FILINGS + late), db_path=db)
    r = ps.load_reasons("2026-11-30", db_path=db)
    z = r[r.symbol == "ZETWERK"]
    assert set(z[z.is_primary == 1].tier) == {"NONE"} and (z.later_today == 1).any()


def test_empty_filings_read_is_an_error(db):
    res = job.run(deps=_deps(filings=[]), db_path=db)
    assert res["error"] and "filings" in res["error"]


def test_degraded_recapture_keeps_a_clean_day(db):
    good = job.run(deps=_deps(ex_date=lambda d: (INTERARCH_SPLIT, None)), db_path=db)
    assert good["error"] is None
    before = ps.load_card("2026-11-30", db_path=db).set_index("symbol").loc["INTERARCH", "factor"]
    bad = job.run(deps=_deps(ex_date=lambda d: ([], "403 Forbidden")), db_path=db)
    after = ps.load_card("2026-11-30", db_path=db).set_index("symbol").loc["INTERARCH", "factor"]
    assert before == pytest.approx(0.2) and after == pytest.approx(0.2)
    assert bad["error"] and "kept" in bad["error"]


def test_run_error_for_the_day_is_readable(db):
    job.run(deps=_deps(filings=[]), db_path=db)
    assert "filings" in (ps.last_run_for("2026-11-30", db_path=db) or {}).get("error", "")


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
    """capture_only fetches prev-session bhav (one prior file) but never the trade date."""
    def boom(d):
        if d == TD:
            raise AssertionError("capture_only must not fetch the trade date's bhavcopy")
        return _small_bhav(d)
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

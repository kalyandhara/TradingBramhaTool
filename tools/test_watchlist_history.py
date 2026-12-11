"""Watchlist history: every add and remove is kept, whoever makes it."""
import sqlite3

import pandas as pd
import pytest

import portfolio_db as db
from desk_pages import watchlist_history_page as page


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db.init_db()
    return db


def test_add_remove_readd_keeps_two_stays(desk):
    desk.add_watchlist_symbol("tcs", "Home rail")
    desk.remove_watchlist_symbol("TCS")
    desk.add_watchlist_symbol("TCS", "Screener")
    h = desk.get_watchlist_history()
    assert list(h["source"]) == ["Screener", "Home rail"]
    assert pd.isna(h["removed_at"][0]) and h["removed_at"][1]


def test_adding_a_watched_name_again_keeps_the_first_stay(desk):
    desk.add_watchlist_symbol("TCS", "first")
    desk.add_watchlist_symbol("TCS", "second")
    h = desk.get_watchlist_history()
    assert list(h["source"]) == ["first"] and h["removed_at"].isna().all()


def test_names_already_listed_are_opened_from_their_date_once(desk):
    c = sqlite3.connect(desk.DB_PATH)
    c.executescript("DROP TRIGGER trg_wlh_add; DELETE FROM watchlist_history;"
                    "INSERT INTO watchlist VALUES ('INFY','2026-10-01','old');")
    c.close()
    desk.init_db(); desk.init_db()
    h = desk.get_watchlist_history()
    assert h[["symbol", "added_at", "source"]].values.tolist() == [["INFY", "2026-10-01", "old"]]


def test_named_lists_rename_and_delete(desk):
    i = desk.create_watchlist("Banks")
    desk.add_watchlist_item(i, "SBIN"); desk.add_watchlist_item(i, "SBIN")
    desk.rename_watchlist(i, "PSU")
    desk.delete_watchlist(i)
    h = desk.get_watchlist_history()
    assert len(h) == 1 and h["list_name"][0] == "PSU" and h["removed_at"][0]


def test_hits_come_from_all_three_stores(desk):
    desk.save_scanner_run("Near Pivot", [{"symbol": "TCS"}], "2026-12-01")
    desk.save_daily_opportunities([{"symbol": "TCS", "rank": 4}], "2026-12-01")
    assert set(desk.get_screener_hits("tcs")["screener"]) == {"Near Pivot", "Opportunity Hub"}
    assert len(desk.get_screener_runs()) == 2 and desk.get_screened_symbols() == ["TCS"]
    assert desk.get_screener_hits("NOPE").empty


def test_frames():
    runs = pd.DataFrame([(d, s) for s in "AB" for d in ("2026-12-01", "2026-12-02", "2026-12-03")
                         if (s, d) != ("B", "2026-12-02")], columns=["run_date", "screener"])
    hits = pd.DataFrame([("2026-12-01", "A", None), ("2026-12-02", "A", None),
                         ("2026-12-01", "B", None), ("2026-12-03", "B", None)],
                        columns=["run_date", "screener", "rank"])
    s = page.summary_frame(hits, runs, {"B"}).set_index("Screener")
    assert list(s.index) == ["B", "A"]
    assert s.loc["B", "In a row now"] == 2      # the day B did not run is not a break
    assert s.loc["A", "In a row now"] == 0 and s.loc["B", "Type"] == "Warning"
    g = page.grid_frame(hits, runs, ["B", "A"], 2)
    assert g.loc["B"].tolist() == ["●", ""] and g.loc["A"].tolist() == ["·", "●"]
    assert page.summary_frame(hits[:0], runs, set()).empty


def test_stays_frame():
    h = pd.DataFrame({"list_name": ["Watchlist"] * 2, "symbol": ["A", "B"],
                      "added_at": ["2026-12-01", "2026-12-01 10:00:00"],
                      "removed_at": [None, "2026-12-04 09:00:00"], "source": ["Dash — ", None]})
    f = page.stays_frame(h, pd.Timestamp("2026-12-11"))
    assert f["Days"].tolist() == [10, 3] and f["Status"].tolist() == ["Watching", "Removed"]
    assert f["Added from"].tolist() == ["Dash", ""]
    assert page.stays_frame(h[:0]).empty

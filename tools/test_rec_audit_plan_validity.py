"""Recommendation audit — plan scoring, price-contamination gate, download lock.

Cases A-1..A-6 and DI-1/DI-4 of trading-wiki
`analyses/Wickline-Gap-Analysis-and-Backtest-Audit.md`.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import pytest

import rec_audit as ra
import rec_audit_job as job
import rec_audit_replay as rp

SESS = pd.bdate_range("2026-08-03", periods=40)


def _after(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"],
                        index=SESS[1:1 + len(rows)], dtype=float)


def _flat(px=100.0, n=40, **tail):
    d = pd.DataFrame({"open": px, "high": px * 1.01, "low": px * 0.99, "close": px,
                      "volume": 1e6}, index=SESS[:n])
    return d


def _ep(**kw):
    return {"episode_id": "x", "symbol": "A", "rec_date": SESS[0], **kw}


# ── A-1 / A-2: entry already past a level ────────────────────────────────────
@pytest.mark.parametrize("stop,target", [(95, 110), (95, 112), (112, 130), (115, 130)])
def test_an_entry_at_or_past_a_level_is_not_tradable(stop, target):
    after = _after([(112, 140, 80, 112)])
    assert ra.plan_outcome(after, stop, target) == ("not_tradable", None)


def test_a_gap_between_the_levels_is_still_tradable():
    assert ra.plan_outcome(_after([(105, 111, 104, 110)]), 95, 110) == ("target_first", 1)


# ── A-3: shorts ──────────────────────────────────────────────────────────────
def test_short_plan_is_the_mirror_of_a_long():
    down, up = (100, 101, 89, 90), (100, 106, 99, 105)
    assert ra.plan_outcome(_after([down]), 105, 90) == ("target_first", 1)
    assert ra.plan_outcome(_after([up]), 105, 90) == ("stop_first", 1)
    assert ra.plan_outcome(_after([(100, 106, 89, 95)]), 105, 90) == ("ambiguous", 1)
    assert ra.plan_outcome(_after([(100, 101, 99, 100)]), 105, 90) == ("neither", None)
    assert ra.plan_outcome(_after([(106, 107, 80, 90)]), 105, 90) == ("not_tradable", None)
    assert ra.plan_outcome(_after([(88, 89, 80, 85)]), 105, 90) == ("not_tradable", None)


def test_plan_side():
    assert ra.plan_side(None, 95, 110) == "long"
    assert ra.plan_side(None, 105, 90) == "short"
    assert ra.plan_side(100, 105, None) == "short"      # stop above the planned entry
    assert ra.plan_side(100, 95, None) == "long"
    assert ra.plan_side(None, 95, None) == "long"
    assert ra.plan_side(100, None, None) is None


# ── A-4 / A-5: corporate actions ─────────────────────────────────────────────
def test_a_bonus_after_the_pick_halves_the_levels():
    bars = _flat(50.0)                                  # ₹100 stock, 1:1 bonus, adjusted bars
    ep = _ep(close=100.0, entry=100.0, stop=90.0, target=120.0)
    raw = ra.episode_outcome(ep, bars, None)
    assert raw["plan_outcome"] == "bad_levels"          # never a false "stop hit"
    o = ra.episode_outcome(ep, bars, None, splits=pd.Series({SESS[20]: 2.0}))
    assert o["plan_outcome"] == "neither" and o["plan_scale"] == 0.5


def test_a_split_on_or_before_the_pick_day_does_not_scale():
    ep = _ep(close=100.0, stop=90.0, target=120.0)
    o = ra.episode_outcome(ep, _flat(), None, splits=pd.Series({SESS[0]: 2.0}))
    assert o["plan_scale"] == 1.0 and o["plan_outcome"] == "neither"


def test_small_dividend_adjustment_leaves_the_outcome_alone():
    ep = _ep(close=100.0, stop=90.0, target=120.0)
    assert ra.episode_outcome(ep, _flat(99.2), None)["plan_outcome"] == "neither"


# ── A-6: later bars never change a matured reading ───────────────────────────
def test_returns_do_not_move_when_later_bars_arrive():
    bars = _flat()
    bars["close"] = [100 + i for i in range(40)]
    bars["high"], bars["low"] = bars["close"] + 1, 99.0
    a = ra.episode_outcome(_ep(), bars.head(23), bars.head(23))
    b = ra.episode_outcome(_ep(), bars, bars)
    for k in ("ret_5", "excess_5", "ret_21", "excess_21"):
        assert a[k] == b[k]


# ── Aggregates leave unjudgeable plans out of the rate ───────────────────────
def test_target_first_rate_ignores_plans_that_could_not_be_judged():
    df = pd.DataFrame({"ret_21": [1.0] * 5, "excess_21": [1.0] * 5, "status": ["matured"] * 5,
                       "plan_outcome": ["target_first", "stop_first", "not_tradable",
                                        "bad_levels", "neither"]})
    s = ra.summarise(df)
    assert s["target_first_rate"] == 50.0 and s["plans"] == 3
    assert s["plans_not_tradable"] == 1 and s["plans_bad_levels"] == 1


# ── DI-1: run dates holding other stocks' prices ─────────────────────────────
def _recs(day, closes):
    return pd.DataFrame({"run_date": pd.Timestamp(day),
                         "symbol": [f"S{i}" for i in range(len(closes))], "close": closes})


def test_contaminated_dates_are_found_and_a_single_coincidence_is_not():
    bad = _recs("2026-08-03", [522.55, 522.55, 10.1, 10.1, 7.0])
    ok = _recs("2026-08-04", [50.0, 50.0, 10.1, 11.1, 7.0])
    got = ra.contaminated_run_dates(pd.concat([bad, ok]))
    assert got == {pd.Timestamp("2026-08-03"): 4}
    assert ra.contaminated_run_dates(ok.drop(columns="close")) == {}


def _fake(tickers, start, end):
    out = {job.MARKET: _flat(), job.SMALLCAP: _flat()}
    return out | {f"S{i}.NS": _flat() for i in range(5)}


def _audit(recs, tmp_path, **kw):
    return job.run_audit(recs, as_of=date(2026, 9, 25), download=_fake,
                         sector_fetch=lambda d: (None, None), db_path=tmp_path / "a.db", **kw)


def test_contaminated_picks_are_stored_as_excluded_and_a_clean_relisting_counts(tmp_path):
    recs = pd.concat([_recs("2026-08-03", [5.0, 5.0, 6.0, 6.0, 7.0]),
                      _recs("2026-08-05", [100.0])], ignore_index=True)
    rep = _audit(recs, tmp_path)
    s, df = rep["summary"], rep["episodes_df"]
    assert s["excluded"] == 5 and s["n"] == 1
    assert s["excluded_run_dates"] == ["2026-08-03"]
    ex = df[df["status"] == "excluded"]
    assert len(ex) == 5 and ex["ret_21"].isna().all() and not ex["failure"].any()
    assert df["episode_id"].is_unique
    assert "2026-08-03" in job.format_report(rep)
    stored = job.load_latest(tmp_path / "a.db")["episodes"]
    assert (stored["status"] == "excluded").sum() == 5


def test_run_all_applies_the_shortlists_bad_dates_to_every_source(tmp_path):
    opp = pd.concat([_recs("2026-08-03", [5.0, 5.0, 6.0, 6.0]), _recs("2026-08-05", [100.0])],
                    ignore_index=True)
    scn = pd.DataFrame({"run_date": pd.to_datetime(["2026-08-03", "2026-08-05"]),
                        "symbol": ["S1", "S1"], "scanner": ["X", "Y"],
                        "entry": None, "stop": None, "target": None})
    reps = job.run_all(as_of=date(2026, 9, 25), download=_fake, universe=[],
                       sector_fetch=lambda d: (None, None), db_path=tmp_path / "a.db",
                       sources=("opportunity", "scanner"),
                       recs_by_source={"opportunity": opp, "scanner": scn})
    assert reps["scanner"]["summary"]["excluded"] == 1 and reps["scanner"]["summary"]["n"] == 1


def test_splits_survive_the_bar_cache(tmp_path):
    def dl(tickers, start, end):
        s0 = _flat(50.0)
        s0["split"] = 0.0
        s0.loc[SESS[20], "split"] = 2.0
        return _fake(tickers, start, end) | {"S0.NS": s0}

    recs = _recs("2026-08-03", [100.0]).assign(stop=90.0, target=120.0)
    for fetch in (True, False):
        rep = job.run_audit(recs, as_of=date(2026, 9, 25), download=dl, fetch=fetch,
                            sector_fetch=lambda d: (None, None), db_path=tmp_path / "a.db")
        assert rep["episodes_df"].iloc[0]["plan_outcome"] == "neither"


def test_split_download_carries_yahoos_split_column():
    raw = pd.concat({"A.NS": _flat(n=3).rename(columns=str.title)
                    .assign(**{"Stock Splits": [0.0, 2.0, None]})}, axis=1)
    assert job._split_download(raw, ["A.NS"])["A.NS"]["split"].tolist() == [0.0, 2.0, 0.0]


# ── Proposals that no longer hold are withdrawn; decisions are not touched ───
def test_a_pending_proposal_that_no_longer_holds_is_withdrawn_then_reopened(tmp_path):
    p = {"slice": "sector", "value": "IT", "direction": "up", "n": 40, "median_excess": 1.0,
         "t_weekly": 2.5, "months": 3, "proposal": "p"}
    q = {**p, "value": "Energy"}
    conn = job.connect(tmp_path / "a.db")
    job.record_proposals(conn, "opportunity", [p, q], date(2026, 9, 1))
    conn.commit()
    job.decide(2, "accepted", db_path=tmp_path / "a.db")
    job.record_proposals(conn, "opportunity", [], date(2026, 9, 2))
    conn.commit()
    got = dict(conn.execute("SELECT value, decision FROM audit_decisions"))
    assert got == {"IT": "withdrawn", "Energy": "accepted"}
    job.record_proposals(conn, "opportunity", [p], date(2026, 9, 3))
    rows = conn.execute("SELECT decision FROM audit_decisions WHERE value='IT'").fetchall()
    assert rows == [("pending",)]
    conn.close()


# ── Replay agrees with the audit ─────────────────────────────────────────────
def test_replay_scales_levels_and_mirrors_a_short_gap():
    bars = _flat(50.0)
    bars.loc[SESS[2], ["open", "high", "low", "close"]] = [56.0, 57.0, 55.0, 56.0]
    ep = _ep(close=100.0, entry=100.0, stop=105.0, target=90.0)
    ep |= ra.episode_outcome(ep, bars, None, splits=pd.Series({SESS[20]: 2.0}))
    assert (ep["plan_outcome"], ep["plan_sessions"], ep["plan_side"]) == ("stop_first", 2, "short")
    f = rp.replay_frame(ep, bars, None)
    assert f["levels"]["stop"] == 52.5 and f["exit_px"] == 56.0     # gapped: filled at the open


def test_replay_says_why_a_plan_was_not_judged():
    ep = _ep(close=100.0, stop=90.0, target=99.0)
    ep |= ra.episode_outcome(ep, _flat(), None)
    assert "Not tradable" in rp.footer_line(ep, rp.replay_frame(ep, _flat(), None))


# ── DI-4: one yfinance download at a time ────────────────────────────────────
def test_threaded_fetches_never_overlap_and_keep_their_own_symbol(monkeypatch):
    import data_source
    import screener_pipeline as sp
    active, worst, guard = [0], [0], threading.Lock()

    def download(ticker, **kw):
        with guard:
            active[0] += 1
            worst[0] = max(worst[0], active[0])
        time.sleep(0.005)
        with guard:
            active[0] -= 1
        px = float(ticker.removesuffix(".NS")[1:])
        idx = pd.bdate_range("2024-01-01", periods=sp.MIN_BARS + 5)
        return pd.DataFrame({c: px for c in ("Open", "High", "Low", "Close")}
                            | {"Volume": 1e9}, index=idx)

    monkeypatch.setattr(sp.yf, "download", download)
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda i: sp.fetch_ohlcv(f"S{i}"), range(1, 25)))
    assert worst[0] == 1
    assert [g["close"].iloc[-1] for g in got] == list(range(1, 25))
    assert data_source.YFinanceSource._lock is sp.YF_LOCK      # one lock for the process

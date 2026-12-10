"""Recommendation audit — a bearish signal is judged on the fall it called.

Stored columns stay price facts (ret_21 = -8 means the stock fell 8%); only the
judgement (`rec_audit.directional`) is flipped.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

import opportunity_hub as oh
import rec_audit as ra
import rec_audit_job as job
import rec_audit_replay as rp
import scanner_templates as sc

SESS = pd.bdate_range("2026-08-03", periods=40)


def _bars(step=0.0, n=40):
    c = pd.Series([100.0 + step * i for i in range(n)], index=SESS[:n])
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6})


def _ep(side="short", **kw):
    return {"episode_id": "x", "symbol": "A", "rec_date": SESS[0], "side": side, **kw}


# ── Which way did the signal point? ──────────────────────────────────────────
@pytest.mark.parametrize("scanner,card,want", [
    ("Downside Risk", {}, "short"),
    ("Support Breakdown", {}, "short"),
    ("Inverted Flag & Pole", {}, "short"),                              # even without levels
    ("Symmetrical Triangle (bilateral)", {"direction": "bilateral"}, "neutral"),
    ("VWAP Mean Reversion", {"direction": "bearish"}, "short"),
    ("VWAP Mean Reversion", {"direction": "long"}, "long"),
    ("Harmonic Reversal (XABCD)", {"direction": "bullish"}, "long"),
    ("Renko Flip (structure change)", {"renko_dir": "DOWN"}, "short"),
    ("Renko Flip (structure change)", {"renko_dir": "UP"}, "long"),
    ("Pullback Entry", {"renko_dir": "DOWN"}, "long"),       # context on the card, not the call
    ("Some Retired Scanner", {"stop": 110.0, "target": 90.0}, "short"),
    ("Pullback Entry", {}, "long"),
])
def test_signal_side(scanner, card, want):
    assert job.signal_side(scanner, card) == want


def test_every_risk_and_neutral_scanner_in_the_registry_has_its_side():
    for name, v in sc.SCANNERS.items():
        if v.get("category") == "Risk" or name in oh.RISK_SCANNERS:
            assert job.signal_side(name, {}) == "short", name
        if v.get("category") == "Neutral" or name in oh.NEUTRAL_SCANNERS:
            assert job.signal_side(name, {}) == "neutral", name


# ── The flip itself ──────────────────────────────────────────────────────────
def test_directional_flips_shorts_once_and_leaves_longs_and_the_input_alone():
    df = pd.DataFrame({"side": ["short", "long", "neutral"], "ret_21": [-8.0, -8.0, -8.0],
                       "excess_21": [-6.0, -6.0, -6.0], "mfe": [2.0, 2.0, 2.0],
                       "mae": [-10.0, -10.0, -10.0], "sector": ["IT"] * 3, "sec_21": [1.0] * 3})
    d = ra.directional(ra.directional(df))
    assert d["ret_21"].iloc[:2].tolist() == [8.0, -8.0] and pd.isna(d["ret_21"].iloc[2])
    assert d["excess_21"].iloc[0] == 6.0 and d["sec_21"].iloc[0] == -1.0
    assert (d["mfe"].iloc[0], d["mae"].iloc[0]) == (10.0, -2.0)
    assert d["sector"].tolist() == ["IT"] * 3
    assert df["ret_21"].tolist() == [-8.0] * 3
    row = ra.directional_row(ra.directional_row(df.iloc[0]))
    assert row["ret_21"] == 8.0 and row["mfe"] == 10.0


def test_rows_without_a_side_are_longs():
    df = pd.DataFrame({"ret_21": [5.0], "excess_21": [5.0]})
    assert ra.directional(df)["ret_21"].tolist() == [5.0]


# ── Outcomes and failures ────────────────────────────────────────────────────
def test_a_fall_is_a_success_for_a_bearish_signal_and_a_rise_is_a_failure():
    mkt = _bars()
    for step, failed in ((-0.5, False), (0.5, True)):
        ep = _ep()
        o = ra.episode_outcome(ep, _bars(step), mkt)
        assert (o["ret_21"] > 0) == (step > 0)                     # still the price fact
        assert ra.is_failure({**o, "side": "short"}) is failed
        assert ra.is_failure({**o, "side": "long"}) is (not failed)
        assert ra.is_failure({**o, "side": "neutral"}) is False


def test_postmortem_tags_for_a_failed_short_use_its_own_direction():
    up = _bars()
    up.loc[SESS[3]:, ["open", "high", "low", "close"]] += 12.0      # a +12% session against it
    o = ra.episode_outcome(_ep(), up, _bars())
    tags = ra.postmortem_tags(_ep(), {**o, "side": "short"})
    assert "EVENT_GAP" in tags and "SETUP_FAILED" in tags
    assert "EVENT_GAP" not in ra.postmortem_tags(_ep("long"), {**o, "side": "long"})


# ── Aggregates ───────────────────────────────────────────────────────────────
def _frame(side, excess, n_weeks=10, per=4):
    rows = []
    for w in range(n_weeks):
        for k in range(per):
            d = pd.Timestamp("2026-08-03") + pd.Timedelta(weeks=w)
            x = excess + (0.5 if w % 2 else -0.5)
            rows.append({"rec_date": d, "entry_date": d, "scanner": "Downside Risk", "side": side,
                         "ret_21": x, "excess_21": x, "excess_sc_21": x, "excess_ew_21": x,
                         "status": "matured", "failure": False})
    return pd.DataFrame(rows)


def test_a_bearish_scanner_whose_stocks_fell_is_proposed_up_not_down():
    df = _frame("short", -3.0)
    p = ra.propose(df, ("scanner",))
    assert [x["direction"] for x in p] == ["up"]
    assert "bearish" in p[0]["proposal"] and p[0]["median_excess"] > 0
    assert [x["direction"] for x in ra.propose(_frame("long", -3.0), ("scanner",))] == ["down"]


def test_every_aggregate_agrees_on_direction():
    df = _frame("short", -3.0)
    s = ra.summarise(df)
    assert s["hit_rate"] == 100.0 and s["median_excess"] > 0 and s["t_excess_weekly"] > 0
    assert ra.attribution(df, "scanner").iloc[0]["median_excess"] > 0
    assert (ra.cohorts(df, (21,))["med_excess_21"].dropna() > 0).all()


def test_neutral_signals_are_counted_but_never_judged():
    df = pd.concat([_frame("neutral", -3.0), _frame("long", 2.0)], ignore_index=True)
    s = ra.summarise(df)
    assert s["no_side"] == 40 and s["n"] == 40 and s["median_excess"] > 0


def test_paper_portfolio_shorts_a_bearish_signal_and_skips_a_neutral_one():
    bars, mkt = {"A": _bars(-1.0)}, _bars()
    one = pd.DataFrame({"symbol": ["A"], "entry_date": [SESS[1]], "side": ["short"]})
    p = ra.paper_portfolio(one, bars, mkt)
    assert p["basket"].iloc[-1] > 1 and p["market"].iloc[-1] == 1
    assert ra.paper_portfolio(one.assign(side="neutral"), bars, mkt).empty


# ── End to end ───────────────────────────────────────────────────────────────
def test_the_job_stores_raw_returns_with_a_side_and_judges_by_it(tmp_path):
    recs = pd.DataFrame({"run_date": pd.Timestamp("2026-08-03"), "symbol": ["DN", "DN"],
                         "scanner": ["Downside Risk", "Pullback Entry"],
                         "side": ["short", "long"], "entry": None, "stop": None, "target": None})

    def fake(t, s, e):
        return {job.MARKET: _bars(), job.SMALLCAP: _bars(), "DN.NS": _bars(-0.5)}

    rep = job.run_audit(recs, as_of=date(2026, 9, 25), download=fake, source="scanner",
                        sector_fetch=lambda d: (None, None), db_path=tmp_path / "a.db")
    df = rep["episodes_df"].set_index("scanner")
    assert df.loc["Downside Risk", "ret_21"] == df.loc["Pullback Entry", "ret_21"] < 0
    assert not df.loc["Downside Risk", "failure"] and df.loc["Pullback Entry", "failure"]
    assert rep["summary"]["hit_rate"] == 50.0
    assert set(rep["slices"]["side"]["side"]) == {"long", "short"}


# ── Replay ───────────────────────────────────────────────────────────────────
def test_replay_judges_a_bearish_pick_by_the_fall():
    ep = _ep(scanner="Downside Risk", failure=False)
    ep |= ra.episode_outcome(ep, _bars(-0.5), _bars())
    f = rp.replay_frame(ep, _bars(-0.5), None)
    ids = [t for _, t in rp.verdict(ep, f)["items"]]
    assert "THESIS_CORRECT" in ids and "OUTCOME_POSITIVE" in ids
    eps = pd.DataFrame([ep])
    assert len(rp.replay_candidates(eps, "winners", None, 21)) == 1
    assert "bearish" in rp.replay_label(ep, 21)
    ls = {x["id"]: x["text"] for x in rp.lessons(ep)}
    assert "NEVER_WORKED" not in ls and "RS_HELD" in ls and "-" in ls["RS_HELD"]


# ── A proposal must also hold against the average stock ──────────────────────
def test_a_proposal_needs_the_equal_weight_benchmark_to_agree():
    df = _frame("long", -3.0)
    assert ra.propose(df, ("scanner",))[0]["t_weekly_ew"] < -2
    flat = df.assign(excess_ew_21=[0.5, -0.5] * (len(df) // 2))      # only lagged the index
    assert ra.propose(flat, ("scanner",)) == []
    assert ra.propose(df.assign(excess_ew_21=-df["excess_21"]), ("scanner",)) == []
    assert ra.propose(df.drop(columns="excess_ew_21"), ("scanner",)) == []   # no reading, no case


@pytest.mark.parametrize("col", ["excess_21", "excess_ew_21"])
def test_a_proposal_needs_median_and_t_to_agree(col):
    df = _frame("long", 3.0)
    few = df.groupby("rec_date").cumcount() == 0                     # one big winner a week
    skew = df["excess_21"] * 0.01 + few.map({True: 30.0, False: -1.0})
    assert ra.weekly_t(df, skew) > 2 and skew.median() < 0
    assert ra.propose(df.assign(**{col: skew}), ("scanner",)) == []

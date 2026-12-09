"""Tests for eod_chain — Trading_Bramha-5d5.

What is pinned: the step ORDER is the data dependency (scanner before the
shortlist, digest last), subsets keep chain order, and a failed step is
recorded without killing the chain unless asked.
"""
import io

import eod_chain as ec


def test_steps_are_in_dependency_order():
    assert ec.STEPS.index("daily_scanner") < ec.STEPS.index("opportunity_daily")
    assert ec.STEPS.index("opportunity_daily") < ec.STEPS.index("daily_digest")
    assert ec.STEPS[-1] == "daily_digest"
    assert ec.STEPS[0] == "equity_snapshot"


def test_run_chain_runs_every_step_in_order(monkeypatch):
    seen = []
    monkeypatch.setattr(ec, "_run_step",
                        lambda jid, t, out: (seen.append(jid), ("ok", 1.0))[1])
    results = ec.run_chain(["a", "b"], step_timeout=1, stop_on_error=False,
                           out=io.StringIO())
    assert seen == ["a", "b"] and results == {"a": "ok", "b": "ok"}


def test_failed_step_does_not_stop_chain_by_default(monkeypatch):
    outcomes = iter(["FAILED (boom)", "ok"])
    monkeypatch.setattr(ec, "_run_step",
                        lambda jid, t, out: (next(outcomes), 1.0))
    results = ec.run_chain(["a", "b"], step_timeout=1, stop_on_error=False,
                           out=io.StringIO())
    assert results == {"a": "FAILED (boom)", "b": "ok"}


def test_stop_on_error_ends_the_chain(monkeypatch):
    seen = []
    def fake(jid, t, out):
        seen.append(jid)
        return ("FAILED", 1.0)
    monkeypatch.setattr(ec, "_run_step", fake)
    results = ec.run_chain(["a", "b", "c"], step_timeout=1, stop_on_error=True,
                           out=io.StringIO())
    assert seen == ["a"] and list(results) == ["a"]


def test_only_and_from_selection():
    # mirrors main()'s selection logic without running anything
    want = ["daily_digest", "equity_snapshot"]
    steps = [s for s in ec.STEPS if s in want]
    assert steps == ["equity_snapshot", "daily_digest"]   # chain order, not arg order
    tail = ec.STEPS[ec.STEPS.index("rec_audit"):]
    assert tail[0] == "rec_audit" and tail[-1] == "daily_digest"


def test_enabled_steps_defaults_to_all(monkeypatch):
    import portfolio_db as db
    monkeypatch.setattr(db, "get_setting", lambda k: None)
    assert ec.enabled_steps() == ec.STEPS


def test_enabled_steps_reads_setting(monkeypatch):
    import portfolio_db as db
    monkeypatch.setattr(db, "get_setting",
                        lambda k: "daily_scanner,daily_digest" if k == ec.STEPS_SETTING else None)
    assert ec.enabled_steps() == ["daily_scanner", "daily_digest"]


def test_enabled_steps_survives_db_failure(monkeypatch):
    import portfolio_db as db
    def boom(k): raise RuntimeError("db down")
    monkeypatch.setattr(db, "get_setting", boom)
    assert ec.enabled_steps() == ec.STEPS

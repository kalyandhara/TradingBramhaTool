"""retention.py: dry run touches nothing, --apply quarantines, rules cover the tree.

Policy: trading-wiki/DATA_RETENTION_POLICY.md. Every test builds its own cache,
tools and trash folders under tmp_path; nothing here reads or writes the real cache.
"""
from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retention as ret  # noqa: E402

DAY = 86400
NOW = time.time()


def _ctx(tmp_path: Path) -> ret.Ctx:
    cache, tools, trash = (tmp_path / n for n in ("cache", "tools", "trash"))
    for p in (cache, tools, trash):
        p.mkdir()
    return ret.Ctx(cache=cache, tools=tools, trash=trash, now=NOW)


def _file(path: Path, age_days: float, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    t = NOW - age_days * DAY
    os.utime(path, (t, t))
    return path


def _ops(actions, rule_id):
    return [a for a in actions if a.rule == rule_id]


# ── (a) files untouched for N days ───────────────────────────────────────────

def test_old_symbol_files_are_planned_and_fresh_ones_kept(tmp_path):
    ctx = _ctx(tmp_path)
    old = _file(ctx.cache / "ownership" / "OLD.json", 400)
    _file(ctx.cache / "ownership" / "NEW.json", 10)
    _file(ctx.cache / "earnings" / "GONE.json", 366)
    acts = _ops(ret.plan(ctx), "a-ownership-earnings")
    assert sorted(a.path.name for a in acts) == ["GONE.json", "OLD.json"]
    assert all(a.op == "trash" for a in acts)
    assert old.exists()                      # planning never touches disk


def test_dry_run_changes_nothing(tmp_path):
    ctx = _ctx(tmp_path)
    old = _file(ctx.cache / "concalls" / "X.json", 200)
    report = ret.run(ctx, apply=False)
    assert old.exists()
    assert not any(ctx.trash.iterdir())
    assert "dry run" in report.result_line()


def test_apply_moves_to_dated_trash_keeping_relative_path(tmp_path):
    ctx = _ctx(tmp_path)
    old = _file(ctx.cache / "concalls" / "X.json", 200, b"abc")
    ret.run(ctx, apply=True)
    assert not old.exists()
    moved = ctx.trash / ret.today_str(ctx) / "cache" / "concalls" / "X.json"
    assert moved.read_bytes() == b"abc"
    manifest = (ctx.trash / ret.today_str(ctx) / "manifest.jsonl").read_text()
    assert "a-concalls" in manifest


# ── (b) keep-forever folders are never planned ───────────────────────────────

def test_keep_forever_folders_are_untouched_however_old(tmp_path):
    ctx = _ctx(tmp_path)
    for d in ("cardinality_deep", "participant_oi", "b19_verdicts", "nse_indices"):
        _file(ctx.cache / d / "f.csv", 5000)
    _file(ctx.cache / "plan_baseline_frames.pkl", 5000)   # loose study output
    assert ret.plan(ctx) == []


# ── (c) scanner snapshots: gzip after 14 d, delete after 365 d ────────────────

def test_scanner_snapshots_gzip_then_delete(tmp_path):
    ctx = _ctx(tmp_path)
    young = _file(ctx.cache / "scanner_daily_20261120_1.json", 5, b'{"a":1}')
    mid = _file(ctx.cache / "scanner_daily_20261001_1.json", 30, b'{"b":2}')
    _file(ctx.cache / "scanner_daily_20250101_1.json.gz", 400)
    acts = _ops(ret.plan(ctx), "c-scanner-snapshots")
    assert {(a.op, a.path.name) for a in acts} == {
        ("gzip", "scanner_daily_20261001_1.json"),
        ("trash", "scanner_daily_20250101_1.json.gz")}
    ret.run(ctx, apply=True)
    gz = mid.with_name(mid.name + ".gz")
    assert gzip.decompress(gz.read_bytes()) == b'{"b":2}'
    assert abs(gz.stat().st_mtime - (NOW - 30 * DAY)) < 2   # keeps the run's age
    assert not mid.exists() and young.exists()


# ── (c) DB rows: export, then delete ─────────────────────────────────────────

def _jobs_db(ctx: ret.Ctx) -> Path:
    db = ctx.tools / "trading_bramha.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE job_runs (id INTEGER PRIMARY KEY, job_id TEXT, started_at TEXT)")
    con.executemany("INSERT INTO job_runs (job_id, started_at) VALUES (?, ?)",
                    [("a", "2024-01-01T10:00:00"), ("b", "2099-01-01T10:00:00")])
    con.commit()
    con.close()
    return db


def test_old_job_runs_are_exported_then_deleted(tmp_path):
    ctx = _ctx(tmp_path)
    db = _jobs_db(ctx)
    acts = _ops(ret.plan(ctx), "c-job-runs")
    assert len(acts) == 1 and acts[0].rows == 1
    ret.run(ctx, apply=True)
    con = sqlite3.connect(db)
    assert [r[0] for r in con.execute("SELECT job_id FROM job_runs")] == ["b"]
    con.close()
    exported = ctx.trash / ret.today_str(ctx) / "db" / "trading_bramha.db.job_runs.jsonl"
    assert json.loads(exported.read_text().splitlines()[0])["job_id"] == "a"


def test_missing_db_or_table_plans_nothing(tmp_path):
    ctx = _ctx(tmp_path)
    assert _ops(ret.plan(ctx), "c-job-runs") == []


# ── (c) alert feeds: lines older than 365 d ──────────────────────────────────

def test_alert_feed_drops_old_lines_keeps_new_and_unparseable(tmp_path):
    ctx = _ctx(tmp_path)
    feed = ctx.cache / "alerts" / "alerts.jsonl"
    feed.parent.mkdir(parents=True)
    lines = [json.dumps({"ts": "2020-01-01T00:00:00Z", "s": "old"}),
             json.dumps({"ts": "2099-01-01T00:00:00Z", "s": "new"}),
             "not json"]
    feed.write_text("\n".join(lines) + "\n", encoding="utf-8")
    seen = _file(ctx.cache / "alerts" / "filings_seen.json", 9999, b"{}")
    acts = _ops(ret.plan(ctx), "c-alert-feeds")
    assert len(acts) == 1 and acts[0].rows == 1
    ret.run(ctx, apply=True)
    kept = feed.read_text(encoding="utf-8").splitlines()
    assert kept == lines[1:]
    assert seen.exists()                      # dedup state is never trimmed


# ── (c) logs: over 10 MB keeps the newest 2 MB ───────────────────────────────

def test_big_log_keeps_its_tail_from_a_line_start(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path)
    monkeypatch.setattr(ret, "LOG_CAP_BYTES", 1000)
    monkeypatch.setattr(ret, "LOG_KEEP_BYTES", 200)
    log = ctx.tools / "logs" / "job.log"
    log.parent.mkdir()
    body = "".join(f"line {i:04d}\n" for i in range(200))      # 2,000 bytes
    log.write_text(body, encoding="utf-8", newline="\n")
    _file(ctx.tools / "small.log", 1, b"tiny")
    acts = _ops(ret.plan(ctx), "c-logs")
    assert [a.path.name for a in acts] == ["job.log"]
    ret.run(ctx, apply=True)
    tail = log.read_bytes().decode("utf-8")
    assert len(tail) <= 200 and tail.startswith("line ") and body.endswith(tail)


# ── (d) screener profile and session ─────────────────────────────────────────

def test_profile_render_caches_cleared_login_kept(tmp_path):
    ctx = _ctx(tmp_path)
    prof = ctx.cache / "pw_screener_profile"
    _file(prof / "Default" / "Cache" / "data_0", 1)
    _file(prof / "GrShaderCache" / "x", 1)
    cookies = _file(prof / "Default" / "Network" / "Cookies", 1)
    ret.run(ctx, apply=True)
    assert not (prof / "Default" / "Cache").exists()
    assert not (prof / "GrShaderCache").exists()
    assert cookies.exists()
    # secrets-adjacent data is erased, not quarantined
    assert not list(ctx.trash.rglob("data_0"))


def test_idle_profile_is_erased_whole(tmp_path):
    ctx = _ctx(tmp_path)
    prof = ctx.cache / "pw_screener_profile"
    _file(prof / "Default" / "Network" / "Cookies", 61)
    _file(prof / "Default" / "Cache" / "data_0", 1)   # cache mtime does not count as use
    acts = ret.plan(ctx)
    assert [(a.rule, a.op) for a in acts] == [("d-profile-idle", "erase")]
    ret.run(ctx, apply=True)
    assert not prof.exists()


def test_stale_session_file_is_erased(tmp_path):
    ctx = _ctx(tmp_path)
    sess = ctx.cache / "screener_session.json"
    sess.write_text(json.dumps({"sessionid": "s", "captured_at_epoch": NOW - 31 * DAY}))
    assert [a.op for a in _ops(ret.plan(ctx), "d-session-file")] == ["erase"]
    sess.write_text(json.dumps({"sessionid": "s", "captured_at_epoch": NOW - 5 * DAY}))
    assert _ops(ret.plan(ctx), "d-session-file") == []


# ── trash purge ──────────────────────────────────────────────────────────────

def test_trash_older_than_14_days_is_purged(tmp_path):
    ctx = _ctx(tmp_path)
    (ctx.trash / "2000-01-01").mkdir()
    (ctx.trash / ret.today_str(ctx)).mkdir()
    (ctx.trash / "not-a-date").mkdir()
    acts = _ops(ret.plan(ctx), "trash-purge")
    assert [a.path.name for a in acts] == ["2000-01-01"]


# ── coverage: a new folder or table is a finding until classified ────────────

def test_unclassified_folder_and_table_are_reported(tmp_path):
    ctx = _ctx(tmp_path)
    (ctx.cache / "brand_new_feed").mkdir()
    _jobs_db(ctx)
    con = sqlite3.connect(ctx.tools / "trading_bramha.db")
    con.execute("CREATE TABLE mystery (x)")
    con.close()
    folders, tables = ret.uncovered(ctx)
    assert folders == ["brand_new_feed"]
    assert tables == ["trading_bramha.db:mystery"]


def test_every_rule_has_a_known_category_and_kind():
    ids = [r.id for r in ret.RULES]
    assert len(ids) == len(set(ids))
    for r in ret.RULES:
        assert r.category in {"a", "b", "c", "d"}, r.id
        assert r.kind in ret.PLANNERS, r.id


@pytest.mark.skipif(not ret.CACHE_ROOT.exists(), reason="no live cache here")
def test_the_live_cache_and_dbs_are_fully_classified():
    """The policy's promise: every cache folder and DB table has a rule. A new
    folder fails here until it is added to RULES (and the policy page)."""
    folders, tables = ret.uncovered(ret.Ctx.live())
    assert folders == [] and tables == [], (folders, tables)

#!/usr/bin/env python3
"""retention.py — the desk's data retention job.

Policy (the numbers and why): trading-wiki/DATA_RETENTION_POLICY.md. RULES below
is that policy as data; the page and the table must agree.

    py -3 tools/retention.py            # dry run: report what each rule would do
    py -3 tools/retention.py --apply    # act on it

Safety, in order of importance:
  * Dry run is the default. Nothing changes without --apply.
  * Removed files and DB rows are QUARANTINED, not deleted: files move to
    <trash>/<YYYY-MM-DD>/<root>/<relative path>, rows are exported to
    <trash>/<date>/db/<db>.<table>.jsonl before the DELETE. Trash days older
    than TRASH_DAYS are purged. <trash> is %LOCALAPPDATA%\\TradingBramha\\retention_trash
    (next to the cache).
  * Category (d) — the logged-in screener.in profile and session — is ERASED,
    not quarantined: keeping a copy of a secret for 14 days defeats the TTL.
  * Category (b) is never planned: keep-forever rules exist only so coverage
    can prove every folder and table was classified. Unknown folders and loose
    files are never touched; `uncovered()` reports them instead.
  * A locked file (a log held open by a running job) is skipped and reported.
"""
from __future__ import annotations

import argparse
import fnmatch
import gzip
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cache_paths import CACHE_ROOT

HERE = Path(__file__).resolve().parent
DAY = 86400
TRASH_DAYS = 14
VACUUM_FREE_FRACTION = 0.20
LOG_CAP_BYTES = 10 * 1024 * 1024
LOG_KEEP_BYTES = 2 * 1024 * 1024

#: Pure render caches inside the screener Chromium profile. Clearing them does
#: not log the profile out; their mtimes do not count as "the profile was used".
PROFILE_CACHE_DIRS = (
    "Default/Cache", "Default/Code Cache", "Default/GPUCache",
    "Default/DawnGraphiteCache", "Default/DawnWebGPUCache",
    "GrShaderCache", "ShaderCache", "GraphiteDawnCache",
)


@dataclass(frozen=True)
class Ctx:
    cache: Path
    tools: Path
    trash: Path
    now: float

    @classmethod
    def live(cls) -> "Ctx":
        return cls(cache=CACHE_ROOT, tools=HERE,
                   trash=CACHE_ROOT.parent / "retention_trash", now=time.time())

    def root(self, name: str) -> Path:
        return {"cache": self.cache, "tools": self.tools}[name]


@dataclass(frozen=True)
class Rule:
    """One line of the policy. `targets` are "cache:<glob>", "tools:<glob>" or
    "db:<file>:<table>" (table may be "*"). `days` is the age threshold."""
    id: str
    category: str               # a | b | c | d
    kind: str                   # a key of PLANNERS
    targets: tuple[str, ...]
    days: int | None = None
    column: str | None = None   # rows_older: the ISO date/time column
    gzip_days: int | None = None
    note: str = ""


RULES: tuple[Rule, ...] = (
    # ── (a) re-fetchable market data ─────────────────────────────────────────
    Rule("a-ownership-earnings", "a", "files_older",
         ("cache:ownership/*", "cache:earnings/*"), days=365,
         note="per-symbol, overwritten on refresh; untouched a year = left the universe"),
    Rule("a-concalls", "a", "files_older", ("cache:concalls/*",), days=180),
    Rule("a-llm", "a", "files_older", ("cache:llm/*",), days=180),
    Rule("a-fetch-log", "a", "rows_older", ("db:intraday.db:fetch_log",),
         days=90, column="fetched_at"),
    Rule("a-health-checks", "a", "rows_older", ("db:trading_bramha.db:health_checks",),
         days=90, column="timestamp"),
    Rule("a-overwritten", "a", "keep", ("cache:pledge/",),
         note="overwritten in place, nothing accumulates"),
    # ── (b) keep forever, back up ────────────────────────────────────────────
    Rule("b-study-output", "b", "keep", tuple(f"cache:{d}/" for d in (
        "b19_verdicts", "event_study", "sbc_reading", "gex", "pcr", "yoga",
        "rule_runs", "bilateral_expansion", "fixtures"))),
    Rule("b-frozen-inputs", "b", "keep", tuple(f"cache:{d}/" for d in (
        "cardinality_deep", "multibagger_bars", "overlap", "cardinality",
        "backtest", "svp_bars", "ob_rules", "movers_edge", "pit_quality")),
        note="Yahoo re-adjusts history: a re-fetch cannot reproduce a result"),
    Rule("b-archives", "b", "keep", (
        "cache:participant_oi/", "cache:nse_indices/",
        "db:intraday.db:bars", "db:rec_audit.db:*")),
    Rule("b-ledgers", "b", "keep", tuple(f"db:trading_bramha.db:{t}" for t in (
        "daily_opportunities", "daily_opportunity_cards", "hidden_treasures",
        "scanner_run_cache", "equity_snapshots", "sentiment_history",
        "pcr_index_history", "rs_rank_walk", "universe_ratings", "positions",
        "watchlist", "watchlist_items", "watchlists", "watchlist_history", "symbol_notes",
        "scanner_saved", "settings", "alerts")) + (
        "db:reversal_calendar.db:*", "db:llm_reads.db:*"),
        note="rec_audit_job rebuilds from ALL of the first four every night"),
    Rule("b-preopen", "b", "keep", ("db:preopen.db:*",),
         note="NSE serves only the latest auction; a missed day is unrecoverable"),
    Rule("b-history-tables", "b", "keep", (
        "db:trading_bramha.db:sector_dim", "db:trading_bramha.db:red_flag_eval"),
        note="SCD2 sector history; flag first_seen/duration are computed from every past row"),
    # ── (c) runtime history ──────────────────────────────────────────────────
    Rule("c-scanner-snapshots", "c", "gzip_then_delete",
         ("cache:scanner_daily_*.json",), gzip_days=14, days=365,
         note="second copy: hits are also in scanner_run_cache"),
    Rule("c-job-runs", "c", "rows_older", ("db:trading_bramha.db:job_runs",),
         days=400, column="started_at", note="Job History offers a 365-day window"),
    Rule("c-external-prunes", "c", "external", (
        "db:trading_bramha.db:snapshots", "db:trading_bramha.db:sector_map"),
        note="snapshot_store.prune(90) via snapshot_refresh; prune_sector_map(keep=6)"),
    Rule("c-alert-feeds", "c", "jsonl_older",
         ("cache:alerts/alerts.jsonl", "cache:alerts/filings.jsonl"), days=365),
    Rule("c-alert-state", "c", "keep", ("cache:alerts/",),
         note="*_seen.json / alert_state.json stop repeat emails: never trimmed"),
    Rule("c-logs", "c", "log_cap", ("tools:logs/*.log", "tools:*.log")),
    # ── (d) secrets and sessions ─────────────────────────────────────────────
    Rule("d-profile-idle", "d", "dir_idle", ("cache:pw_screener_profile/",), days=60),
    Rule("d-profile-caches", "d", "clear_caches", ("cache:pw_screener_profile/",)),
    Rule("d-session-file", "d", "session_file", ("cache:screener_session.json",), days=30),
)


@dataclass
class Action:
    rule: str
    op: str                     # trash | gzip | erase | rows | jsonl_trim | log_trim | purge
    path: Path
    bytes: int = 0
    rows: int = 0
    extra: dict = field(default_factory=dict)
    status: str = "planned"


# ── helpers ──────────────────────────────────────────────────────────────────
def today_str(ctx: Ctx) -> str:
    return datetime.fromtimestamp(ctx.now).strftime("%Y-%m-%d")


def _split(target: str) -> tuple[str, str]:
    root, _, rest = target.partition(":")
    return root, rest


def _files(ctx: Ctx, target: str) -> list[Path]:
    root, pattern = _split(target)
    base = ctx.root(root)
    return sorted(p for p in base.glob(pattern) if p.is_file())


def _age_days(ctx: Ctx, p: Path) -> float:
    return (ctx.now - p.stat().st_mtime) / DAY


def _tree_bytes(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def _cutoff_iso(ctx: Ctx, days: int) -> str:
    return datetime.fromtimestamp(ctx.now - days * DAY).strftime("%Y-%m-%dT%H:%M:%S")


def _ts_epoch(value) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def _line_ts(line: str) -> float | None:
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return _ts_epoch(row.get("ts")) if isinstance(row, dict) else None


def _profile_last_used(prof: Path) -> float:
    """Newest mtime of a profile file outside its render caches."""
    skip = [prof / d for d in PROFILE_CACHE_DIRS]
    newest = 0.0
    for f in prof.rglob("*"):
        if f.is_file() and not any(s in f.parents for s in skip):
            newest = max(newest, f.stat().st_mtime)
    return newest


# ── planners: rule -> actions (read-only) ────────────────────────────────────
def _plan_files_older(ctx: Ctx, r: Rule) -> list[Action]:
    return [Action(r.id, "trash", p, p.stat().st_size)
            for t in r.targets for p in _files(ctx, t) if _age_days(ctx, p) > r.days]


def _plan_gzip_then_delete(ctx: Ctx, r: Rule) -> list[Action]:
    out = []
    for t in r.targets:
        for p in _files(ctx, t):
            if _age_days(ctx, p) > r.gzip_days:
                out.append(Action(r.id, "gzip", p, p.stat().st_size))
        for p in _files(ctx, t + ".gz"):
            if _age_days(ctx, p) > r.days:
                out.append(Action(r.id, "trash", p, p.stat().st_size))
    return out


def _plan_rows_older(ctx: Ctx, r: Rule) -> list[Action]:
    out = []
    for t in r.targets:
        _, rest = _split(t)
        db_name, _, table = rest.partition(":")
        db = ctx.tools / db_name
        if not db.exists():
            continue
        cutoff = _cutoff_iso(ctx, r.days)
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            n = con.execute(f'SELECT count(*) FROM "{table}" WHERE "{r.column}" < ?',
                            (cutoff,)).fetchone()[0]
        except sqlite3.OperationalError:     # table or column missing
            n = 0
        finally:
            con.close()
        if n:
            out.append(Action(r.id, "rows", db, rows=n,
                              extra={"table": table, "column": r.column, "cutoff": cutoff}))
    return out


def _plan_jsonl_older(ctx: Ctx, r: Rule) -> list[Action]:
    out = []
    cutoff = ctx.now - r.days * DAY
    for t in r.targets:
        for p in _files(ctx, t):
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            old = sum(1 for ln in lines if (ts := _line_ts(ln)) is not None and ts < cutoff)
            if old:
                out.append(Action(r.id, "jsonl_trim", p, rows=old, extra={"cutoff": cutoff}))
    return out


def _plan_log_cap(ctx: Ctx, r: Rule) -> list[Action]:
    return [Action(r.id, "log_trim", p, p.stat().st_size - LOG_KEEP_BYTES)
            for t in r.targets for p in _files(ctx, t)
            if p.stat().st_size > LOG_CAP_BYTES]


def _target_dirs(ctx: Ctx, r: Rule) -> list[Path]:
    out = []
    for t in r.targets:
        root, rest = _split(t)
        p = ctx.root(root) / rest.rstrip("/")
        if p.is_dir():
            out.append(p)
    return out


def _is_idle(ctx: Ctx, prof: Path, days: int) -> bool:
    return (ctx.now - _profile_last_used(prof)) / DAY > days


def _idle_days() -> int:
    return next(r.days for r in RULES if r.id == "d-profile-idle")


def _plan_dir_idle(ctx: Ctx, r: Rule) -> list[Action]:
    return [Action(r.id, "erase", p, _tree_bytes(p))
            for p in _target_dirs(ctx, r) if _is_idle(ctx, p, r.days)]


def _plan_clear_caches(ctx: Ctx, r: Rule) -> list[Action]:
    out = []
    for prof in _target_dirs(ctx, r):
        if _is_idle(ctx, prof, _idle_days()):
            continue                      # d-profile-idle erases the whole profile
        for d in PROFILE_CACHE_DIRS:
            p = prof / d
            if p.is_dir():
                out.append(Action(r.id, "erase", p, _tree_bytes(p)))
    return out


def _plan_session_file(ctx: Ctx, r: Rule) -> list[Action]:
    out = []
    for t in r.targets:
        for p in _files(ctx, t):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                ts = float(data.get("captured_at_epoch") or 0)
            except (ValueError, OSError, AttributeError):
                ts = 0.0
            if (ctx.now - ts) / DAY > r.days:
                out.append(Action(r.id, "erase", p, p.stat().st_size))
    return out


def _plan_nothing(ctx: Ctx, r: Rule) -> list[Action]:
    return []


PLANNERS = {
    "files_older": _plan_files_older,
    "gzip_then_delete": _plan_gzip_then_delete,
    "rows_older": _plan_rows_older,
    "jsonl_older": _plan_jsonl_older,
    "log_cap": _plan_log_cap,
    "dir_idle": _plan_dir_idle,
    "clear_caches": _plan_clear_caches,
    "session_file": _plan_session_file,
    "keep": _plan_nothing,
    "external": _plan_nothing,
}

_DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _plan_trash_purge(ctx: Ctx) -> list[Action]:
    if not ctx.trash.is_dir():
        return []
    out = []
    for d in sorted(ctx.trash.iterdir()):
        if d.is_dir() and _DATE_DIR.match(d.name):
            age = (ctx.now - datetime.strptime(d.name, "%Y-%m-%d").timestamp()) / DAY
            if age > TRASH_DAYS + 1:
                out.append(Action("trash-purge", "purge", d, _tree_bytes(d)))
    return out


def plan(ctx: Ctx) -> list[Action]:
    acts: list[Action] = []
    for r in RULES:
        acts += PLANNERS[r.kind](ctx, r)
    return acts + _plan_trash_purge(ctx)


# ── coverage ─────────────────────────────────────────────────────────────────
def uncovered(ctx: Ctx) -> tuple[list[str], list[str]]:
    """Cache folders and DB tables that no rule names. Loose cache files are
    not checked: an unknown loose file is kept, which is the safe default."""
    folders, tables = set(), set()
    for r in RULES:
        for t in r.targets:
            root, rest = _split(t)
            if root == "cache" and "/" in rest:
                folders.add(rest.split("/", 1)[0])
            elif root == "db":
                tables.add(rest)
    bad_f = sorted(d.name for d in ctx.cache.iterdir()
                   if d.is_dir() and d.name not in folders)
    bad_t = []
    for db in sorted(ctx.tools.glob("*.db")):
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            names = [n for (n,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'")]
        finally:
            con.close()
        for n in names:
            if not any(fnmatch.fnmatchcase(f"{db.name}:{n}", pat) for pat in tables):
                bad_t.append(f"{db.name}:{n}")
    return bad_f, bad_t


# ── apply ────────────────────────────────────────────────────────────────────
def _trash_dest(ctx: Ctx, p: Path) -> Path:
    day = ctx.trash / today_str(ctx)
    for name, base in (("cache", ctx.cache), ("tools", ctx.tools)):
        try:
            dest = day / name / p.relative_to(base)
            break
        except ValueError:
            continue
    else:
        dest = day / "other" / p.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    n, stem = 1, dest.name
    while dest.exists():
        dest = dest.with_name(f"{stem}.{n}")
        n += 1
    return dest


def _do_gzip(ctx: Ctx, a: Action) -> None:
    p = a.path
    gz = p.with_name(p.name + ".gz")
    tmp = gz.with_name(gz.name + ".tmp")
    st = p.stat()
    tmp.write_bytes(gzip.compress(p.read_bytes()))
    os.replace(tmp, gz)
    os.utime(gz, (st.st_atime, st.st_mtime))      # the .gz keeps the run's age
    shutil.move(str(p), _trash_dest(ctx, p))


def _do_rows(ctx: Ctx, a: Action) -> None:
    table, col, cutoff = a.extra["table"], a.extra["column"], a.extra["cutoff"]
    out = ctx.trash / today_str(ctx) / "db" / f"{a.path.name}.{table}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(a.path, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(f'SELECT * FROM "{table}" WHERE "{col}" < ?', (cutoff,)).fetchall()
        with out.open("a", encoding="utf-8") as fh:     # exported BEFORE the delete
            for row in rows:
                fh.write(json.dumps(dict(row), default=str) + "\n")
        cur = con.execute(f'DELETE FROM "{table}" WHERE "{col}" < ?', (cutoff,))
        con.commit()
        a.rows = cur.rowcount
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _do_jsonl_trim(ctx: Ctx, a: Action) -> None:
    p, cutoff = a.path, a.extra["cutoff"]
    keep, drop = [], []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        ts = _line_ts(line)
        (drop if ts is not None and ts < cutoff else keep).append(line)
    _trash_dest(ctx, p).write_text("".join(f"{x}\n" for x in drop), encoding="utf-8")
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("".join(f"{x}\n" for x in keep), encoding="utf-8", newline="\n")
    os.replace(tmp, p)
    a.rows = len(drop)


def _do_log_trim(ctx: Ctx, a: Action) -> None:
    """Keep the newest LOG_KEEP_BYTES from a line start; the head goes to trash.
    Rewritten in place (r+b), so a job appending to it keeps its handle."""
    p = a.path
    size = p.stat().st_size
    with p.open("r+b") as fh:
        fh.seek(max(0, size - LOG_KEEP_BYTES))
        tail = fh.read()
        nl = tail.find(b"\n")
        tail = tail[nl + 1:] if nl >= 0 else tail
        cut = size - len(tail)
        fh.seek(0)
        with _trash_dest(ctx, p).open("wb") as out:
            remaining = cut
            while remaining > 0:
                chunk = fh.read(min(1 << 20, remaining))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)
        fh.seek(0)
        fh.write(tail)
        fh.truncate()
    a.bytes = cut


def _do_erase(ctx: Ctx, a: Action) -> None:
    if a.path.is_dir():
        shutil.rmtree(a.path)
    else:
        a.path.unlink()


def _do_trash(ctx: Ctx, a: Action) -> None:
    shutil.move(str(a.path), _trash_dest(ctx, a.path))


APPLIERS = {
    "trash": _do_trash, "gzip": _do_gzip, "rows": _do_rows,
    "jsonl_trim": _do_jsonl_trim, "log_trim": _do_log_trim,
    "erase": _do_erase, "purge": _do_erase,
}


def _maybe_vacuum(db: Path) -> str | None:
    con = sqlite3.connect(db, timeout=30)
    try:
        free = con.execute("PRAGMA freelist_count").fetchone()[0]
        pages = con.execute("PRAGMA page_count").fetchone()[0] or 1
        if free / pages <= VACUUM_FREE_FRACTION:
            return None
        con.execute("VACUUM")
        return f"vacuumed {db.name} ({free}/{pages} pages were free)"
    except sqlite3.OperationalError as e:
        return f"vacuum skipped {db.name}: {e}"
    finally:
        con.close()


# ── report ───────────────────────────────────────────────────────────────────
@dataclass
class Report:
    applied: bool
    actions: list[Action]
    uncovered_folders: list[str]
    uncovered_tables: list[str]
    notes: list[str] = field(default_factory=list)

    def result_line(self) -> str:
        mode = "applied" if self.applied else "dry run"
        mb = sum(a.bytes for a in self.actions) / 1e6
        rows = sum(a.rows for a in self.actions)
        skipped = sum(1 for a in self.actions if a.status.startswith("skipped"))
        unc = len(self.uncovered_folders) + len(self.uncovered_tables)
        return (f"{mode} · {len(self.actions)} actions · {mb:.1f} MB · {rows} rows"
                f" · {skipped} skipped · {unc} unclassified")

    def text(self) -> str:
        lines = [f"Retention {'APPLY' if self.applied else 'DRY RUN'} — policy: "
                 "trading-wiki/DATA_RETENTION_POLICY.md"]
        by_rule: dict[str, list[Action]] = {}
        for a in self.actions:
            by_rule.setdefault(a.rule, []).append(a)
        for r in RULES:
            acts = by_rule.pop(r.id, [])
            if acts:
                mb = sum(a.bytes for a in acts) / 1e6
                rows = sum(a.rows for a in acts)
                ops = ",".join(sorted({a.op for a in acts}))
                lines.append(f"  [{r.category}] {r.id:22} {len(acts):5} x {ops:12} "
                             f"{mb:8.1f} MB {rows:7} rows")
            else:
                lines.append(f"  [{r.category}] {r.id:22}     - ({r.kind})")
        for rid, acts in by_rule.items():
            lines.append(f"  [-] {rid:22} {len(acts):5} x purge        "
                         f"{sum(a.bytes for a in acts) / 1e6:8.1f} MB")
        for a in self.actions:
            if a.status.startswith("skipped"):
                lines.append(f"  ! {a.rule}: {a.path} — {a.status}")
        for f in self.uncovered_folders:
            lines.append(f"  ? unclassified cache folder: {f} (kept; add a rule)")
        for t in self.uncovered_tables:
            lines.append(f"  ? unclassified table: {t} (kept; add a rule)")
        lines += [f"  {n}" for n in self.notes]
        lines.append(f"##RESULT {self.result_line()}")
        return "\n".join(lines)


def run(ctx: Ctx, *, apply: bool) -> Report:
    actions = plan(ctx)
    folders, tables = uncovered(ctx)
    report = Report(apply, actions, folders, tables)
    if not apply:
        return report
    day = ctx.trash / today_str(ctx)
    touched_dbs: set[Path] = set()
    for a in actions:
        try:
            APPLIERS[a.op](ctx, a)
            a.status = "done"
            if a.op == "rows":
                touched_dbs.add(a.path)
        except (OSError, sqlite3.OperationalError) as e:
            a.status = f"skipped: {type(e).__name__}: {e}"
        if a.op != "purge":
            day.mkdir(parents=True, exist_ok=True)
            with (day / "manifest.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"rule": a.rule, "op": a.op, "path": str(a.path),
                                     "bytes": a.bytes, "rows": a.rows,
                                     "status": a.status}) + "\n")
    for db in sorted(touched_dbs):
        note = _maybe_vacuum(db)
        if note:
            report.notes.append(note)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Desk data retention (dry run by default).")
    ap.add_argument("--apply", action="store_true",
                    help="act on the plan (default: dry run, report only)")
    args = ap.parse_args(argv)
    print(run(Ctx.live(), apply=args.apply).text())
    return 0


if __name__ == "__main__":
    sys.exit(main())

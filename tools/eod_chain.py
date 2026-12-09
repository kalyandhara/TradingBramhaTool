#!/usr/bin/env python3
"""eod_chain.py — the evening jobs as ONE ordered chain (Trading_Bramha-5d5).

Until now the EOD sequence was nine scheduled tasks whose order came only
from 5–15-minute clock offsets (Nov-23 audit F-14): the scanner averages
280 s and can still be running when opportunity_daily fires at +5 min, and
a catch-up after sleep fires all of them in the same second. This module
runs the same jobs **sequentially, in dependency order, through their own
.bat wrappers** — so each step still records its own `job_runs` row exactly
as today, and the chain itself is one audited job (`eod_chain`).

Order is the data dependency, not the clock:

    equity_snapshot      portfolio equity row (seconds)
    daily_scanner        57 scanners -> scanner_run_cache      (~5-9 min)
    opportunity_daily    funnel -> daily_opportunities        (~3-7 min)
    sentiment_daily      sentiment_history                    (seconds)
    snapshot_refresh     report snapshots                     (~6-11 min)
    hidden_treasures_daily  small-cap discovery               (~16 min avg)
    growth_snapshot      fundamentals refresh (weekly-ish)    (seconds)
    rec_audit            recommendation audit + monthly report(~2-8 min)
    rec_rescore          pick re-score                        (~10-15 min)
    daily_digest         the email — reads everything above   (seconds)

A step that fails or times out does NOT stop the chain by default — the
digest still goes out with whatever the earlier steps stored, which is
what the offset schedule effectively did anyway. `--stop-on-error` makes
the first failure end the chain. Every step's outcome is read back from
`job_runs` (the .bat's own audit row), so the chain never trusts an exit
code a conhost-wrapped .bat cannot return.

Usage:
    py -3 tools/eod_chain.py                    # all steps
    py -3 tools/eod_chain.py --from opportunity_daily
    py -3 tools/eod_chain.py --only equity_snapshot,daily_digest
    py -3 tools/eod_chain.py --stop-on-error
    py -3 tools/eod_chain.py --step-timeout 3600
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

#: Dependency order. Keep in sync with scheduler_core.JOBS — a step missing
#: there has no .bat and is skipped with a warning, not a crash.
STEPS: list[str] = [
    "equity_snapshot",
    "daily_scanner",
    "opportunity_daily",
    "sentiment_daily",
    "snapshot_refresh",
    "hidden_treasures_daily",
    "growth_snapshot",
    "rec_audit",
    "rec_rescore",
    "daily_digest",
]

DEFAULT_STEP_TIMEOUT = 5400          # 90 min — hidden_treasures worst seen: 51 min

#: db.settings key holding the comma-separated steps the operator enabled in
#: Scheduler Hub. Absent/empty = every step runs (the pre-toggle behaviour).
STEPS_SETTING = "eod_chain_steps"


def enabled_steps() -> list[str]:
    """Chain steps the operator left enabled, in STEPS order.

    Scheduler Hub → EOD Chain → 'Chain steps' writes this setting. A missing
    or unreadable setting means 'all enabled' — the chain must not silently
    drop steps because a settings read failed.
    """
    try:
        import portfolio_db as db
        raw = db.get_setting(STEPS_SETTING)
    except Exception:
        return list(STEPS)
    if not raw:
        return list(STEPS)
    keep = {s.strip() for s in raw.split(",") if s.strip()}
    return [s for s in STEPS if s in keep]


def _bat_for(job_id: str) -> Path | None:
    import scheduler_core as sched
    job = sched.JOBS.get(job_id)
    if job is None:
        return None
    return sched._scanner_bat() if job.id == "daily_scanner" else job.bat_path


def _max_run_id(job_id: str) -> int:
    """Highest job_runs.id for job_id right now — the watermark for 'new row'."""
    try:
        import job_audit as ja
        conn = ja._conn()
        try:
            row = conn.execute(
                "SELECT MAX(id) FROM job_runs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return int(row[0] or 0)
        finally:
            conn.close()
    except Exception:
        return 0


def _step_outcome(job_id: str, min_id: int, started: float) -> str:
    """The step's outcome from its own job_runs row; 'unrecorded' if absent."""
    try:
        import job_audit as ja
        conn = ja._conn()
        try:
            row = conn.execute(
                "SELECT outcome, result FROM job_runs WHERE job_id = ? AND id > ? "
                "ORDER BY id DESC LIMIT 1", (job_id, min_id)).fetchone()
            if row is None:
                return "unrecorded"
            return f"{row[0]}" + (f" ({row[1]})" if row[1] else "")
        finally:
            conn.close()
    except Exception:
        return "unknown"


def _run_step(job_id: str, timeout_s: float, out) -> tuple[str, float]:
    """Run one step's .bat with a hard timeout. Returns (outcome, seconds)."""
    bat = _bat_for(job_id)
    if bat is None or not bat.exists():
        out.write(f"[eod_chain] {job_id}: no .bat found — skipped\n")
        return "skipped", 0.0
    watermark = _max_run_id(job_id)
    t0 = time.time()
    proc = subprocess.Popen(
        ["cmd.exe", "/c", str(bat)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return f"TIMEOUT after {timeout_s:.0f}s", time.time() - t0
    outcome = _step_outcome(job_id, watermark, t0)
    return outcome, time.time() - t0


def run_chain(steps: list[str], *, step_timeout: float,
              stop_on_error: bool, out=None) -> dict:
    """Run the steps in order; returns {step: outcome}."""
    out = out or sys.stdout
    results: dict[str, str] = {}
    for jid in steps:
        out.write(f"[eod_chain] ▶ {jid}\n")
        out.flush()
        outcome, secs = _run_step(jid, step_timeout, out)
        results[jid] = outcome
        out.write(f"[eod_chain] ■ {jid}: {outcome} ({secs:.0f}s)\n")
        out.flush()
        if stop_on_error and not outcome.startswith("ok"):
            out.write(f"[eod_chain] stopping: {jid} did not succeed\n")
            break
    return results


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="from_step", default=None,
                    help="start at this step (inclusive)")
    ap.add_argument("--only", default=None,
                    help="comma-separated subset of steps, in chain order")
    ap.add_argument("--stop-on-error", action="store_true")
    ap.add_argument("--step-timeout", type=float, default=DEFAULT_STEP_TIMEOUT)
    args = ap.parse_args(argv[1:])

    steps = list(STEPS)
    if args.only:
        want = [s.strip() for s in args.only.split(",") if s.strip()]
        steps = [s for s in STEPS if s in want]
        missing = [s for s in want if s not in STEPS]
        if missing:
            print(f"unknown steps: {', '.join(missing)}", file=sys.stderr)
            return 64
    if args.from_step:
        if args.from_step not in STEPS:
            print(f"unknown --from step: {args.from_step}", file=sys.stderr)
            return 64
        steps = steps[steps.index(args.from_step):]

    # The operator's per-step toggles (Scheduler Hub) bound the default run.
    # --only is an explicit override and bypasses them; --from just truncates.
    if not args.only:
        enabled = set(enabled_steps())
        steps = [s for s in steps if s in enabled]
        skipped = [s for s in STEPS if s not in enabled]
        if skipped:
            print(f"[eod_chain] disabled in Scheduler Hub: {', '.join(skipped)}",
                  file=sys.stderr)

    t0 = time.time()
    results = run_chain(steps, step_timeout=args.step_timeout,
                        stop_on_error=args.stop_on_error)
    bad = {k: v for k, v in results.items()
           if not (v == "ok" or v.startswith("ok "))}
    summary = (f"{len(results) - len(bad)}/{len(results)} steps ok · "
               f"{time.time() - t0:.0f}s" +
               (f" · FAILED: {', '.join(f'{k}={v}' for k, v in bad.items())}"
                if bad else ""))
    print(f"##RESULT eod_chain: {summary}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

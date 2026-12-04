#!/usr/bin/env python3
"""preopen_job.py — the daily Pre-Open Gaps run (Scheduler Hub job `preopen_daily`).

capture → ex-date adjust → reasons (T0/T1/T1b/T2/NONE) → bhav turnover history →
outcome back-fill, all into tools/preopen.db.

Runs at 10:00 local (US Eastern) = 20:30 IST winter / 19:30 IST summer: after the
close and after NSE publishes the bhavcopy, on the same weekday as the IST
session. NSE still serves that morning's 09:08 auction snapshot then. The trade
date always comes from the FEED, never this machine's clock.

A failed key=ALL read saves nothing and exits 2 (the .bat logs FAILED): a failed
read is not a quiet day. A day whose bhavcopy is not out yet keeps its outcomes
empty; the next run back-fills up to OUTCOME_BACKFILL_DAYS stored dates.

CLI:
    py -3 -X utf8 tools/preopen_job.py             # full daily run
    py -3 -X utf8 tools/preopen_job.py --dry-run   # run against a throwaway DB, print, save nothing
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import preopen_store as ps  # noqa: E402
from nse_corp_actions import actions_by_symbol  # noqa: E402
from preopen import adjust, card_filter  # noqa: E402
from preopen_outcomes import compute_outcome  # noqa: E402
from preopen_reasons import (pick_primary, reason_window, t0_reasons, t1_reasons,  # noqa: E402
                             t1b_reasons, t2_reasons)

DB_PATH = ps.DB_PATH
OUTCOME_BACKFILL_DAYS = 10
TURNOVER_SESSIONS = 20
_MAX_BHAV_LOOKBACK = 40          # weekdays walked back when filling the turnover history


@dataclass
class Deps:
    fetch_preopen: Callable          # key -> (rows, err)
    fetch_ex_date: Callable          # date -> (rows, err)
    fetch_filings: Callable          # (days, today) -> list[dict]
    fetch_deals_for: Callable        # date -> (deals, err)
    fetch_bhav: Callable             # date -> DataFrame | None
    sector_lookup: Callable          # symbols -> {sym: sector|None}


def _default_deps() -> Deps:
    import nse_corp_actions
    import nse_filings_feed
    import preopen
    import preopen_reasons
    import screener_pipeline
    import sectors

    def fetch_bhav(d: date):
        try:
            return screener_pipeline.fetch_bhavcopy_frame(datetime.combine(d, datetime.min.time()))
        except Exception:
            return None
    return Deps(fetch_preopen=preopen.fetch_preopen,
                fetch_ex_date=nse_corp_actions.fetch_ex_date,
                fetch_filings=lambda days, today: nse_filings_feed.fetch(days=days, today=today),
                fetch_deals_for=preopen_reasons.fetch_deals_for,
                fetch_bhav=fetch_bhav,
                sector_lookup=lambda syms: sectors.lookup(syms))


def _prev_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _capture(deps: Deps, db_path, *, fetch_bhav: bool) -> dict:
    res = {"trade_date": None, "written": 0, "n_card": 0, "reasons": {}, "outcomes_filled": [], "error": None}
    errs: list[str] = []
    rows, err = deps.fetch_preopen("ALL")
    if err or not rows:
        res["error"] = f"pre-open ALL: {err or 'no rows'}"
        ps.log_run(None, n_rows=0, n_card=0, error=res["error"], db_path=db_path)
        return res
    fo_rows, fo_err = deps.fetch_preopen("FO")
    if fo_err:
        errs.append(f"pre-open FO: {fo_err}")
    fo = {r.symbol for r in fo_rows}
    mcap = {r.symbol: r.mcap for r in fo_rows if r.mcap}
    rows = [replace(r, mcap=mcap.get(r.symbol, r.mcap)) for r in rows]

    dated = [r.updated_at for r in rows if r.updated_at]
    td = Counter(t.date() for t in dated).most_common(1)[0][0] if dated else None
    if td is None:
        res["error"] = "pre-open ALL: no dated rows"
        ps.log_run(None, n_rows=0, n_card=0, error=res["error"], db_path=db_path)
        return res
    ca_rows, ca_err = deps.fetch_ex_date(td)
    if ca_err:
        errs.append(f"corporate actions: {ca_err}")
    adjusted = adjust(rows, actions_by_symbol(ca_rows))

    # --- Every fetch happens before any write (B-209 final-review fix 3b) ---
    # Previous session: walk back weekdays from td, up to 7 days. Use a date if
    # it is already stored; otherwise fetch it and save it.
    prev = None
    d = td
    for _ in range(7):
        d = _prev_weekday(d)
        if d.isoformat() in ps.bhav_dates(db_path):
            prev = d
            break
        # Prev-session bhav is always fetchable (even under capture_only);
        # fetch_bhav=False only bars fetching the trade date itself.
        frame = deps.fetch_bhav(d)
        if frame is not None and not frame.empty:
            ps.save_bhav(d.isoformat(), frame, db_path=db_path)
            prev = d
            break
    if prev is None:
        prev = _prev_weekday(td)

    on_day = [a for a in adjusted if a.row.updated_at and a.row.updated_at.date() == td]
    # Look-ahead fix (B-209 final-review fix 2): the window ends at the
    # EARLIEST auction stamp, so a filing made after the first stamp is later_today.
    auction_end = min(a.row.updated_at for a in on_day)
    window = reason_window(td, prev, auction_end)
    card = card_filter(on_day, fo)
    filings = deps.fetch_filings((td - prev).days + 1, td) or []
    if not filings:
        errs.append("filings: empty read")  # fix 3a
    reasons = t0_reasons([a for a in on_day if a.ca_flag]) + t1_reasons(card, filings, window)
    deals, deal_err = deps.fetch_deals_for(prev)
    if deal_err:
        errs.append(f"deals: {deal_err}")
    reasons += t1b_reasons(card, deals)
    sector_of = deps.sector_lookup([a.row.symbol for a in on_day]) or {}
    reasons += t2_reasons(on_day, card, sector_of)
    reasons = pick_primary(reasons, [a.row.symbol for a in card])

    # Partial failure (fix 3b): if anything errored and this day already has a
    # clean run, keep the clean snapshot/reasons instead of overwriting them.
    if errs and ps.has_clean_run(td, db_path=db_path):
        res["trade_date"] = td.isoformat()
        res["written"] = 0
        res["error"] = "; ".join(x for x in errs if x) + f" kept the clean capture of {td.isoformat()}"
        res["_prev"] = prev
        return res

    trade_date, written = ps.save_snapshot(adjusted, fo, captured_at=datetime.now(), db_path=db_path)
    res.update(trade_date=trade_date, written=written)
    ps.save_reasons(trade_date, reasons, db_path=db_path)
    res["n_card"] = len(card)
    res["reasons"] = dict(Counter(r.tier for r in reasons if r.is_primary))
    res["_prev"] = prev
    res["error"] = "; ".join(errs) or None
    return res


def _fill_history(deps: Deps, prev: date, db_path) -> None:
    have = set(ps.bhav_dates(db_path))
    d, n_ok, tries = prev, 0, 0
    while n_ok < TURNOVER_SESSIONS and tries < _MAX_BHAV_LOOKBACK:
        if d.isoformat() in have:
            n_ok += 1
        else:
            frame = deps.fetch_bhav(d)
            tries += 1
            if frame is not None and not frame.empty:
                ps.save_bhav(d.isoformat(), frame, db_path=db_path)
                n_ok += 1
        d = _prev_weekday(d)


def _backfill_outcomes(deps: Deps, db_path) -> list[str]:
    filled = []
    for d in ps.dates_missing_outcomes(db_path=db_path, days=OUTCOME_BACKFILL_DAYS):
        frame = deps.fetch_bhav(date.fromisoformat(d))
        if frame is None or frame.empty:
            continue
        ps.save_bhav(d, frame, db_path=db_path)
        by_sym = {str(s): row for s, row in zip(frame["symbol"], frame.to_dict("records"))}
        card = ps.load_card(d, db_path=db_path)
        outs = [compute_outcome(r.symbol, r.iep, r.adj_prev_close, r.adj_gap_pct, by_sym.get(r.symbol))
                for r in card.itertuples() if r.series == "EQ" and r.iep == r.iep and r.iep]
        if outs:
            ps.save_outcomes(d, outs, db_path=db_path)
            filled.append(d)
    return filled


def run(*, now: datetime | None = None, deps: Deps | None = None, db_path=None) -> dict:
    """Full daily run. `now` is accepted for tests; nothing here reads the clock for dates."""
    deps = deps or _default_deps()
    db_path = db_path or DB_PATH
    res = _capture(deps, db_path, fetch_bhav=True)
    if res["trade_date"] is None:
        res.pop("_prev", None)
        return res
    try:
        _fill_history(deps, res["_prev"], db_path)
        res["outcomes_filled"] = _backfill_outcomes(deps, db_path)
    except Exception as e:  # history/outcomes are recoverable next run; never lose the capture
        res["error"] = "; ".join(x for x in (res["error"], f"outcomes: {type(e).__name__}: {e}") if x)
    res.pop("_prev", None)
    ps.log_run(res["trade_date"], n_rows=res["written"], n_card=res["n_card"], error=res["error"],
               db_path=db_path)
    return res


def capture_only(*, deps: Deps | None = None, db_path=None) -> dict:
    """The card's ↻: capture + reasons now, no bhavcopy traffic."""
    deps = deps or _default_deps()
    db_path = db_path or DB_PATH
    res = _capture(deps, db_path, fetch_bhav=False)
    res.pop("_prev", None)
    if res["trade_date"]:
        ps.log_run(res["trade_date"], n_rows=res["written"], n_card=res["n_card"], error=res["error"],
                   db_path=db_path)
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="use a throwaway DB; save nothing")
    a = ap.parse_args(argv)
    if a.dry_run:
        with tempfile.TemporaryDirectory() as tmp:
            res = run(deps=_default_deps(), db_path=Path(tmp) / "preopen_dry.db")
    else:
        res = run(deps=_default_deps(), db_path=DB_PATH)
    print(json.dumps(res, default=str))
    if res["written"] == 0 and res["error"]:
        return 2
    return 0 if (res["written"] > 0 or res["outcomes_filled"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())

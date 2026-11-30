"""b186c_third_panel.py — B-186c: tour base rates over the third panel.

    py -X utf8 tools/b186c_third_panel.py

The third panel is NIFTY Total Market minus NIFTY 500 (set difference, total-
market order preserved) — disjoint from B-186's nifty500[:300] and
nifty500[300:500]. It reuses B-186's exact method (per-symbol mean subtraction,
per-symbol t-test, thirds check, Holm across the family) over just two
detectors: squeeze (state, magnitude) and gap_down (dated, directional).

Writes `<cache>/b186c_third_panel.json` with asOf, a panel description, the
labelled detector rows and n_symbols_total.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402  (local imports above)
import pandas as pd  # noqa: E402

import tour_base_rates as tbr
import chart_tour as ct
import nse_universe as nu
import crt_sweep_overlap as ov
from cache_paths import CACHE_ROOT

HERE = Path(__file__).resolve().parent
OUT = CACHE_ROOT / "b186c_third_panel.json"
EVAL_BARS = 750
MIN_SYMBOLS, MIN_EVENTS = 30, 100

#: The two detectors this panel measures, verbatim from chart_tour's registry.
DETS = {"squeeze": ct.DETECTORS["squeeze"],
        "gap_down": ct.DETECTORS["gap_down"]}


def third_panel_symbols() -> list[str]:
    """niftytotalmarket minus nifty500, preserving total-market order."""
    total = nu.symbols("niftytotalmarket")
    five_hundred = set(nu.symbols("nifty500"))
    return [s for s in total if s not in five_hundred]


def _worker(sym: str) -> list[dict]:
    df = ov._fetch(sym)
    if df is None or len(df) < EVAL_BARS + 60:
        return []
    start = len(df) - EVAL_BARS
    return tbr.symbol_events(sym, df, DETS, start)


def console_table(labelled: dict) -> None:
    print(f"{'detector':22s} {'label':9s} {'n_events':>9s} {'n_symbols':>10s} "
          f"{'mean20':>10s} {'p20':>9s} {'holm':>9s} {'thirds'}")
    for k in ("squeeze", "gap_down"):
        r = labelled.get(k, {})
        m = r.get("mean20")
        print(f"{k:22s} {r.get('label',''):9s} {r.get('n_events',0):>9d} "
              f"{r.get('n_symbols',0):>10d} "
              f"{'' if m is None else f'{m*100:+.2f}%':>10s} "
              f"{str(r.get('p20')):>9s} {str(r.get('p20_holm')):>9s} "
              f"{r.get('thirds')}")


def main(argv: list[str] | None = None) -> dict:
    syms = third_panel_symbols()
    print(f"third panel: {len(syms)} symbols (niftytotalmarket - nifty500)")

    ap = argparse.ArgumentParser(description="Tour base rates over the third panel")
    ap.add_argument("--panel", type=int, default=len(syms),
                    help="how many panel symbols to use (default: all of them)")
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)

    panel = syms[: a.panel]
    rows: list[dict] = []
    if a.workers > 1:
        from multiprocessing import Pool
        with Pool(a.workers) as pool:
            for k, part in enumerate(pool.imap_unordered(_worker, panel, chunksize=2), 1):
                rows += part
                if k % 25 == 0:
                    print(f"  {k}/{len(panel)} symbols, {len(rows)} events", flush=True)
    else:
        for s in panel:
            rows += _worker(s)

    labelled = tbr.label(tbr.aggregate(rows, list(DETS)))
    console_table(labelled)

    payload = {"asOf": date.today().isoformat(),
               "panel": f"niftytotalmarket - nifty500 ({len(syms)} names), last {EVAL_BARS} "
                        "daily bars via crt_sweep_overlap._fetch, detectors squeeze+gap_down",
               "detectors": labelled,
               "n_symbols_total": len(syms),
               "n_symbols_used": len(panel)}
    tbr.write_atomic(Path(a.out), payload)
    print(Path(a.out))
    return payload


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""b202_ema_base_drilldown.py — B-202: drill-down on the 20 EMA Base Setup scanner.

Pre-registered in trading-wiki/wiki/analyses/B-202-20-EMA-Base-Setup-Drilldown.md
before any real-data run. No real-data run has been made at the time of this commit.

Both the Oct and Nov recommendation audits flag this scanner for "review weight
down" (Oct: n=205, median 21d excess −6.10%, t=−2.87; Nov: n=42, −12.35%, t=−3.82).
The audit shows only the aggregate. This drill-down slices the scanner's stored
hits by score band, sub-component strength, tag, and stop geometry to find which
slice — if any — is worth keeping.

Reads stored hits from portfolio_db.scanner_run_cache (card_json carries the full
scan_ema_base_setup card: score, scores_detail, tags, stop, target, breakout_level,
ema20, rs_raw). For each hit computes 21-session forward excess vs NIFTY 500
(^CRSLDX) using rec_audit_job's bar loader.

Decision rule (pre-registered):
  * If any score band ≥75 shows median excess > 0 with t < 0.05 and n ≥ 30,
    keep the scanner but restrict to that band (raise the firing threshold from
    ≥40 to the proven band).
  * If no band clears positive significant excess, the audit's "review weight down"
    stands; consider down-weighting or retiring the scanner.

Run (Python 3.14):
    python -X utf8 tools/b202_ema_base_drilldown.py   # Python 3.14 has pandas/numpy/scipy + network
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import portfolio_db as db
import rec_audit_job as raj

SCANNER_NAME = "20 EMA Base Setup"
HORIZON = 21
SCORE_FLOOR = 40          # detector's own firing floor — hits below it never fired live
MIN_N = 30
MARKET = "^CRSLDX"        # NIFTY 500

from cache_paths import CACHE_ROOT
OUT = CACHE_ROOT / "b202_ema_base_drilldown.json"


def _t_test(values):
    v = np.array([x for x in values if x is not None], dtype=float)
    v = v[np.isfinite(v)]
    if len(v) < 2 or np.std(v, ddof=1) == 0:
        return None, None, len(v)
    from scipy import stats
    return float(v.mean()), float(stats.ttest_1samp(v, 0.0).pvalue), len(v)


def _load_market(conn):
    mkt = raj.load_bars(conn, [MARKET])
    return mkt.get(MARKET)


def _excess(bars, entry_date, mkt):
    """21-session forward log return minus NIFTY 500's over the same window."""
    after = bars[bars.index > entry_date]
    if len(after) < HORIZON:
        return None
    entry_px = float(after["open"].iloc[0])
    exit_px = float(after["close"].iloc[HORIZON - 1])
    stock_ret = math.log(exit_px / entry_px)
    if mkt is None:
        return stock_ret
    m_after = mkt[mkt.index > entry_date]
    if len(m_after) < HORIZON:
        return stock_ret
    m_entry = float(m_after["open"].iloc[0])
    m_exit = float(m_after["close"].iloc[HORIZON - 1])
    mkt_ret = math.log(m_exit / m_entry)
    return stock_ret - mkt_ret


def main(argv=None):
    ap = argparse.ArgumentParser(description="B-202: 20 EMA Base Setup drill-down")
    ap.add_argument("--as-of", default=None, help="latest run_date to include (default: max in cache)")
    a = ap.parse_args(argv)

    conn = db.get_connection()
    try:
        q = ("SELECT run_date, symbol, card_json FROM scanner_run_cache "
             "WHERE scanner_name = ?")
        params = [SCANNER_NAME]
        if a.as_of:
            q += " AND run_date <= ?"
            params.append(a.as_of)
        q += " ORDER BY run_date"
        rows = pd.read_sql_query(q, conn, params=params)
    finally:
        conn.close()

    if rows.empty:
        print(f"No stored hits for scanner '{SCANNER_NAME}' in scanner_run_cache.")
        return

    print(f"stored hits: {len(rows)} (run_date {rows['run_date'].min()} -> {rows['run_date'].max()})")

    hits = []
    for _, r in rows.iterrows():
        try:
            card = json.loads(r["card_json"]) if r["card_json"] else {}
        except (TypeError, ValueError):
            continue
        score = card.get("score")
        if score is None or score < SCORE_FLOOR:
            continue
        hits.append({
            "run_date": r["run_date"],
            "symbol": r["symbol"],
            "card": card,
        })

    print(f"hits at/above firing floor (≥{SCORE_FLOOR}): {len(hits)}")

    symbols = [h["symbol"] for h in hits]
    conn = raj.connect(raj.DB_PATH)
    try:
        bars_dict = raj.load_bars(conn, [raj.yahoo_symbol(s) for s in symbols])
        mkt = _load_market(conn)
    finally:
        conn.close()

    print(f"loaded bars for {len(bars_dict)} symbols; market bars: {mkt is not None}")

    results = []
    for h in hits:
        sym = h["symbol"]
        bars = bars_dict.get(raj.yahoo_symbol(sym))
        if bars is None or bars.empty:
            continue
        rec_date = pd.Timestamp(h["run_date"])
        excess = _excess(bars, rec_date, mkt)
        if excess is None:
            continue
        card = h["card"]
        risk = None
        stop = card.get("stop")
        last = card.get("entry")
        if stop is not None and last is not None and last > 0:
            risk = (last - stop) / last * 100.0
        results.append({
            "run_date": h["run_date"],
            "symbol": sym,
            "score": float(card["score"]),
            "scores_detail": card.get("scores_detail") or {},
            "tags": card.get("tags") or [],
            "excess": float(excess),
            "risk_pct": risk,
            "broke_out": "Breakout confirmed" in (card.get("tags") or []),
            "near_breakout": "Near breakout" in (card.get("tags") or []),
            "ema20": card.get("ema20"),
            "breakout_level": card.get("breakout_level"),
        })

    print(f"mature hits with 21d forward excess: {len(results)}")
    if not results:
        print("No mature hits — nothing to report.")
        return

    df = pd.DataFrame(results)
    overall_mean, overall_p, overall_n = _t_test(df["excess"])
    print(f"\n=== HEADLINE (all mature hits) ===")
    print(f"n={overall_n}  median excess={df['excess'].median()*100:+.2f}%  "
          f"mean excess={overall_mean*100:+.2f}%  p={overall_p}  "
          f"hit rate (excess>0)={(df['excess']>0).mean()*100:.1f}%")

    bands = [(0, 60, "<60"), (60, 75, "60-74"), (75, 90, "75-89"), (90, 101, "90+")]
    band_rows = []
    for lo, hi, label in bands:
        sub = df[(df["score"] >= lo) & (df["score"] < hi)]
        if len(sub) == 0:
            continue
        m, p, n = _t_test(sub["excess"])
        band_rows.append({
            "band": label, "n": len(sub), "median": float(sub["excess"].median()),
            "mean": m, "p": p, "hit_rate": float((sub["excess"] > 0).mean()),
        })
        print(f"{label:6s} n={len(sub):4d} median={sub['excess'].median()*100:+.2f}% "
              f"mean={'' if m is None else f'{m*100:+.2f}%':>9s} p={p} "
              f"hit_rate={(sub['excess']>0).mean()*100:.1f}%")

    sub_cols = [("candle_quality", "Candle quality"), ("volume_dryup", "Volume dry-up"),
                ("range_compression", "Range compression"), ("higher_lows", "Higher lows"),
                ("breakout_volume", "Breakout volume")]
    sub_rows = []
    for key, label in sub_cols:
        strong = df[df["scores_detail"].apply(lambda d: (d or {}).get(key, 0) >= 14)]
        weak = df[df["scores_detail"].apply(lambda d: (d or {}).get(key, 0) < 14)]
        for tag, sub in (("strong", strong), ("weak", weak)):
            if len(sub) == 0:
                continue
            m, p, n = _t_test(sub["excess"])
            sub_rows.append({
                "component": label, "slice": tag, "n": len(sub),
                "median": float(sub["excess"].median()), "mean": m, "p": p,
            })
            print(f"{label:18s} {tag:7s} n={len(sub):4d} "
                  f"median={sub['excess'].median()*100:+.2f}% "
                  f"mean={'' if m is None else f'{m*100:+.2f}%':>9s} p={p}")

    for label, cond in (("Breakout confirmed", df["broke_out"]),
                        ("Near breakout", df["near_breakout"] & ~df["broke_out"]),
                        ("Neither", ~df["broke_out"] & ~df["near_breakout"])):
        sub = df[cond]
        if len(sub) == 0:
            continue
        m, p, n = _t_test(sub["excess"])
        print(f"{label:20s} n={len(sub):4d} median={sub['excess'].median()*100:+.2f}% "
              f"mean={'' if m is None else f'{m*100:+.2f}%':>9s} p={p}")

    rf = df.dropna(subset=["risk_pct"])
    if len(rf) >= 2:
        med_risk = rf["risk_pct"].median()
        for tag, sub in (("wide stop (risk ≥ median)", rf[rf["risk_pct"] >= med_risk]),
                         ("narrow stop (risk < median)", rf[rf["risk_pct"] < med_risk])):
            m, p, n = _t_test(sub["excess"])
            print(f"{tag:28s} n={len(sub):4d} "
                  f"median risk={sub['risk_pct'].median():.2f}% "
                  f"median excess={sub['excess'].median()*100:+.2f}% "
                  f"mean={'' if m is None else f'{m*100:+.2f}%':>9s} p={p}")

    payload = {
        "asOf": date.today().isoformat(),
        "scanner": SCANNER_NAME,
        "n_stored": int(len(rows)),
        "n_at_floor": len(hits),
        "n_mature": len(results),
        "headline": {
            "n": overall_n,
            "median_excess": float(df["excess"].median()),
            "mean_excess": overall_mean,
            "p": overall_p,
            "hit_rate": float((df["excess"] > 0).mean()),
        },
        "score_bands": band_rows,
        "sub_scores": sub_rows,
    }
    def _write(payload, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, path)
    _write(payload, OUT)
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()

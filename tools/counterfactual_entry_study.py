#!/usr/bin/env python3
"""counterfactual_entry_study.py — counterfactual entry study for recommendation audit.

Evaluates performance differences across entry timing variations:
  - T+0 (Standard open of first session after recommendation)
  - T+1, T+2, T+3, T+5 (Delayed entry by N sessions)
  - Pullback-to-EMA20 (First session touch/breach of 20-day EMA within 5 sessions)

Outputs empirical sample size (n), hit rates, mean excess return vs NIFTY 500,
stop-hit rates, and t-statistics without any fabricated probabilities.
"""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

import rec_audit as ra
import rec_audit_job as raj

TOOLS_DIR = Path(__file__).resolve().parent
DB_PATH = TOOLS_DIR / "rec_audit.db"


def run_study() -> None:
    print("=== Counterfactual Entry Study ===")
    conn = raj.connect(DB_PATH)
    try:
        episodes_df = pd.read_sql_query("SELECT * FROM audit_episodes", conn)
        if episodes_df.empty:
            print("No episodes found in audit_episodes. Run rec_audit_job.py first.")
            return

        # Load market benchmark bars (^CRSLDX) for excess return calculation
        market_bars = raj.load_bars(conn, [raj.MARKET])
        mkt = market_bars.get(raj.MARKET)

        # Get all unique symbols
        symbols = episodes_df["symbol"].dropna().unique().tolist()
        bars_dict = raj.load_bars(conn, [raj.yahoo_symbol(s) for s in symbols])

        print(f"Loaded {len(episodes_df)} episodes, {len(bars_dict)} symbol price series.")

        results = []
        for _, ep in episodes_df.iterrows():
            sym = ep["symbol"]
            y_sym = raj.yahoo_symbol(sym)
            bars = bars_dict.get(y_sym)
            if bars is None or bars.empty:
                continue

            rec_date = pd.Timestamp(ep["rec_date"])
            after = bars[bars.index > rec_date]
            if len(after) < 21:
                continue

            before = bars[bars.index <= rec_date]
            if len(before) < 20:
                continue

            # Calculate EMA 20 on before bars
            ema20 = before["close"].ewm(span=20, adjust=False).mean()
            last_ema = ema20.iloc[-1]

            stop = ep.get("stop")
            if pd.isna(stop):
                stop = None

            # Test entry variations
            # T+0 (Standard entry)
            t0_entry_day = after.index[0]
            t0_px = float(after["open"].iloc[0])

            # Helper to measure outcome from an entry day and price
            def measure_entry(entry_day, entry_px):
                sub_after = after[after.index >= entry_day]
                if len(sub_after) < 21:
                    return None
                exit_day = sub_after.index[20] # 21 sessions
                ret_21 = (float(sub_after["close"].iloc[20]) / entry_px - 1.0) * 100.0

                # Market excess
                mkt_ret = None
                if mkt is not None and entry_day in mkt.index and exit_day in mkt.index:
                    mkt_ret = (float(mkt.at[exit_day, "close"]) / float(mkt.at[entry_day, "open"]) - 1.0) * 100.0
                excess_21 = ret_21 - mkt_ret if mkt_ret is not None else None

                # Stop hit within 21 sessions
                span_window = sub_after.head(21)
                stopped = False
                if stop is not None:
                    stopped = bool((span_window["low"] <= stop).any())

                return {
                    "ret_21": ret_21,
                    "excess_21": excess_21,
                    "stopped": stopped,
                }

            row_res = {"episode_id": ep["episode_id"], "symbol": sym}

            # T+0
            res_t0 = measure_entry(t0_entry_day, t0_px)
            if res_t0:
                row_res["t0_ret"] = res_t0["ret_21"]
                row_res["t0_excess"] = res_t0["excess_21"]
                row_res["t0_stopped"] = res_t0["stopped"]

            # T+1 to T+5 delayed entries
            for delay in (1, 2, 3, 5):
                if len(after) > delay:
                    d_day = after.index[delay]
                    d_px = float(after["open"].iloc[delay])
                    res_d = measure_entry(d_day, d_px)
                    if res_d:
                        row_res[s*f"t{delay}_ret" if False else f"t{delay}_ret"] = res_d["ret_21"]
                        row_res[f"t{delay}_excess"] = res_d["excess_21"]
                        row_res[f"t{delay}_stopped"] = res_d["stopped"]

            # Pullback-to-EMA20 entry (first touch/breach of EMA20 within first 5 sessions)
            pb_day, pb_px = None, None
            for i in range(min(5, len(after))):
                b = after.iloc[i]
                d = after.index[i]
                # Check if low touches or goes below EMA20 (approximate daily EMA)
                if b["low"] <= last_ema:
                    pb_day = d
                    pb_px = float(b["open"]) # Enter on open of pullback day
                    break

            if pb_day is not None:
                res_pb = measure_entry(pb_day, pb_px)
                if res_pb:
                    row_res["pb_ret"] = res_pb["ret_21"]
                    row_res["pb_excess"] = res_pb["excess_21"]
                    row_res["pb_stopped"] = res_pb["stopped"]

            results.append(row_res)

        res_df = pd.DataFrame(results)
        print(f"\nEvaluated counterfactuals on {len(res_df)} mature episodes.")

        # Summary statistics table
        strategies = ["t0", "t1", "t2", "t3", "t5", "pb"]
        summary_rows = []
        for s in strategies:
            ret_col = f"{s}_ret"
            exc_col = f"{s}_excess"
            stop_col = f"{s}_stopped"
            if ret_col not in res_df.columns:
                continue
            valid = res_df.dropna(subset=[ret_col])
            n = len(valid)
            if n == 0:
                continue
            mean_ret = valid[ret_col].mean()
            median_ret = valid[ret_col].median()
            mean_exc = valid[exc_col].mean() if exc_col in valid.columns else float("nan")
            t_val = ra.t_stat(valid[exc_col]) if exc_col in valid.columns else None
            stop_rate = valid[stop_col].mean() * 100.0 if stop_col in valid.columns else float("nan")
            win_rate = (valid[ret_col] > 0).mean() * 100.0

            summary_rows.append({
                "Strategy": s.upper(),
                "n": n,
                "Win Rate (%)": round(win_rate, 2),
                "Mean Ret (%)": round(mean_ret, 2),
                "Median Ret (%)": round(median_ret, 2),
                "Mean Excess (%)": round(mean_exc, 2),
                "t-stat (Excess)": round(t_val, 2) if t_val is not None else "N/A",
                "Stop Hit (%)": round(stop_rate, 2),
            })

        summary_table = pd.DataFrame(summary_rows)
        print("\n" + "="*80)
        print("COUNTERFACTUAL ENTRY STUDY RESULTS (21-Session Horizon)")
        print("="*80)
        print(summary_table.to_string(index=False))
        print("="*80)

        # Save report
        report_path = TOOLS_DIR.parent / "reports" / "audit" / "counterfactual_study_report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_content = f"""# Counterfactual Entry Study Report

Generated on: {pd.Timestamp.now().date().isoformat()}
Dataset size: $n = {len(res_df)}$ mature episodes.

## Summary Table

{summary_table.to_markdown(index=False)}

## Methodology Notes
- **T+0:** Immediate entry at the open of the first session following recommendation close.
- **T+1 to T+5:** Delayed entry at the open of session $N$ after recommendation.
- **Pullback (PB):** Entry on the open of the first session within 5 days where the session low breached or touched the 20-session EMA.
- **Excess Return:** Measured against NIFTY 500 (^CRSLDX) over the exact same holding window.
"""
        report_path.write_text(report_content, encoding="utf-8")
        print(f"\nReport saved to {report_path}")

    finally:
        conn.close()


if __name__ == "__main__":
    run_study()

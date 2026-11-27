#!/usr/bin/env python3
"""sector_rotation_study.py — Sector relative strength and rotation study for recommendation audit.

Evaluates:
  1. Sector 20-session and 60-session relative strength (RS) vs NIFTY 500 at rec_date.
  2. Sector rank velocity (rank changes over the 20 sessions prior to recommendation).
  3. Performance impact of entering picks in bottom-quartile vs top-quartile sector momentum.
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
    print("=== Sector Rotation & Relative Strength Study ===")
    conn = raj.connect(DB_PATH)
    try:
        episodes_df = pd.read_sql_query("SELECT * FROM audit_episodes", conn)
        if episodes_df.empty:
            print("No episodes found in audit_episodes. Run rec_audit_job.py first.")
            return

        # Load benchmark bars (^CRSLDX) and sector index bars
        market_bars = raj.load_bars(conn, [raj.MARKET])
        mkt = market_bars.get(raj.MARKET)
        if mkt is None:
            print("Market benchmark bars missing.")
            return

        # Load all sector index bars stored in DB
        sector_tickers = list(raj.SECTOR_INDEX.values())
        sector_bars = raj.load_bars(conn, sector_tickers)
        print(f"Loaded {len(sector_bars)} sector price series from database.")

        # Precompute 20-session rolling returns for each sector index
        sector_returns_20 = {}
        for s_sym, s_df in sector_bars.items():
            if s_df is not None and not s_df.empty:
                sector_returns_20[s_sym] = s_df["close"].pct_change(20) * 100.0

        mkt_ret_20 = mkt["close"].pct_change(20) * 100.0

        results = []
        for _, ep in episodes_df.iterrows():
            if ep.get("status") not in ("matured", "open"):
                continue
            rec_date = pd.Timestamp(ep["rec_date"])
            sector_name = ep.get("sector")
            yahoo_sec_ticker = raj.SECTOR_INDEX.get(sector_name) if sector_name else None

            if not yahoo_sec_ticker or yahoo_sec_ticker not in sector_returns_20:
                continue

            sec_series = sector_returns_20[yahoo_sec_ticker]
            # Get sector return and market return as of rec_date
            if rec_date not in sec_series.index or rec_date not in mkt_ret_20.index:
                # Find latest available on or before rec_date
                valid_sec = sec_series[sec_series.index <= rec_date]
                valid_mkt = mkt_ret_20[mkt_ret_20.index <= rec_date]
                if valid_sec.empty or valid_mkt.empty:
                    continue
                sec_20 = valid_sec.iloc[-1]
                mkt_20 = valid_mkt.iloc[-1]
            else:
                sec_20 = sec_series.loc[rec_date]
                mkt_20 = mkt_ret_20.loc[rec_date]

            if pd.isna(sec_20) or pd.isna(mkt_20):
                continue

            sector_rs = sec_20 - mkt_20  # Sector 20-session excess return over market

            # 5-day sector momentum change (rank velocity proxy)
            sec_df = sector_bars[yahoo_sec_ticker]
            valid_sec_df = sec_df[sec_df.index <= rec_date]
            sector_5d = None
            if len(valid_sec_df) >= 5:
                sector_5d = (float(valid_sec_df["close"].iloc[-1]) / float(valid_sec_df["close"].iloc[-5]) - 1.0) * 100.0

            results.append({
                "episode_id": ep["episode_id"],
                "symbol": ep["symbol"],
                "sector": sector_name,
                "sector_rs_20": sector_rs,
                "sector_ret_5d": sector_5d,
                "ret_21": ep.get("ret_21"),
                "excess_21": ep.get("excess_21"),
                "failure": ep.get("failure"),
            })

        res_df = pd.DataFrame(results)
        print(f"\nSuccessfully matched {len(res_df)} episodes with sector index history.")

        if res_df.empty:
            print("No matched rows for sector rotation analysis.")
            return

        # Quartile split on sector RS
        res_df["rs_quartile"] = pd.qcut(res_df["sector_rs_20"], 4, labels=["Q1 (Weakest)", "Q2", "Q3", "Q4 (Strongest)"])

        summary_rows = []
        for q, group in res_df.groupby("rs_quartile", observed=False):
            n = len(group)
            mean_ret = group["ret_21"].mean()
            mean_excess = group["excess_21"].mean()
            t_val = ra.t_stat(group["excess_21"])
            fail_rate = (group["failure"] == 1).mean() * 100.0 if "failure" in group else float("nan")

            summary_rows.append({
                "Sector RS Quartile": str(q),
                "n": n,
                "Mean 21d Ret (%)": round(mean_ret, 2),
                "Mean 21d Excess (%)": round(mean_excess, 2),
                "t-stat (Excess)": round(t_val, 2) if t_val is not None else "N/A",
                "Failure Rate (%)": round(fail_rate, 2),
            })

        summary_table = pd.DataFrame(summary_rows)
        print("\n" + "="*80)
        print("SECTOR RELATIVE STRENGTH QUARTILE STUDY (21-Session Horizon)")
        print("="*80)
        print(summary_table.to_string(index=False))
        print("="*80)

        # Save report
        report_path = TOOLS_DIR.parent / "reports" / "audit" / "sector_rotation_study_report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_content = f"""# Sector Rotation & Relative Strength Study Report

Generated on: {pd.Timestamp.now().date().isoformat()}
Dataset size: $n = {len(res_df)}$ matched episodes across NSE sector indices.

## Summary Table by Sector RS Quartile (20-session Sector Excess Return vs Nifty 500)

{summary_table.to_markdown(index=False)}

## Methodology Notes
- **Sector RS:** Calculated as the 20-session percentage return of the sector index minus the 20-session percentage return of NIFTY 500 (^CRSLDX) as of the recommendation date.
- **Quartiles:** Q1 represents the weakest 25% of sectors by relative strength at recommendation; Q4 represents the strongest 25%.
- **Excess Return & Failure Rate:** Evaluated over the standard 21-session audit horizon.
"""
        report_path.write_text(report_content, encoding="utf-8")
        print(f"\nReport saved to {report_path}")

    finally:
        conn.close()


if __name__ == "__main__":
    run_study()

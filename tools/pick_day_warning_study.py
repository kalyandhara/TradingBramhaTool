#!/usr/bin/env python3
"""pick_day_warning_study.py — Pick-day warning signals study for recommendation audit.

Evaluates predictive power of pre-entry warning signals on 21-session failure rates:
  1. Excess 14-day ATR (volatility expansion / range blow-off).
  2. Volume divergence (recommendation day volume < 0.7 x 20-day median volume).
  3. High EMA 20 extension (ext_vs_ema20 > 10%).
  4. Combined warning score vs failure probability.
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
    print("=== Pick-Day Warning Signals Study ===")
    conn = raj.connect(DB_PATH)
    try:
        episodes_df = pd.read_sql_query("SELECT * FROM audit_episodes", conn)
        if episodes_df.empty:
            print("No episodes found in audit_episodes. Run rec_audit_job.py first.")
            return

        symbols = episodes_df["symbol"].dropna().unique().tolist()
        bars_dict = raj.load_bars(conn, [raj.yahoo_symbol(s) for s in symbols])
        print(f"Loaded {len(episodes_df)} episodes, {len(bars_dict)} symbol price series.")

        results = []
        for _, ep in episodes_df.iterrows():
            if ep.get("status") not in ("matured", "open"):
                continue
            sym = ep["symbol"]
            y_sym = raj.yahoo_symbol(sym)
            bars = bars_dict.get(y_sym)
            if bars is None or bars.empty:
                continue

            rec_date = pd.Timestamp(ep["rec_date"])
            before = bars[bars.index <= rec_date]
            if len(before) < 20:
                continue

            # Compute 14-day ATR up to rec_date
            high, low, close = before["high"], before["low"], before["close"]
            tr = pd.concat([
                high - low,
                (high - close.shift(1)).abs(),
                (low - close.shift(1)).abs()
            ], axis=1).max(axis=1)
            atr14 = tr.rolling(14).mean().iloc[-1]
            last_close = close.iloc[-1]
            atr_pct = (atr14 / last_close) * 100.0 if last_close > 0 else 0.0

            # Median ATR over 60 days baseline
            atr_pct_series = (tr / close) * 100.0
            median_atr_60 = atr_pct_series.tail(60).median()
            excess_atr_ratio = atr_pct / median_atr_60 if median_atr_60 > 0 else 1.0
            high_atr = bool(excess_atr_ratio > 1.3) # 30% above median ATR

            # Volume divergence: rec day volume < 0.7 * 20-day median volume
            vol = before["volume"]
            med_vol_20 = vol.tail(20).median()
            rec_vol = vol.iloc[-1]
            vol_divergence = bool(rec_vol < 0.7 * med_vol_20) if med_vol_20 > 0 else False

            # High extension vs EMA 20
            ext_ema = ep.get("ext_vs_ema20")
            if ext_ema is None or pd.isna(ext_ema):
                ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
                ext_ema = (last_close / ema20 - 1.0) * 100.0
            chased = bool(ext_ema > 10.0)

            results.append({
                "episode_id": ep["episode_id"],
                "symbol": sym,
                "excess_atr_ratio": excess_atr_ratio,
                "high_atr": high_atr,
                "vol_divergence": vol_divergence,
                "ext_ema": ext_ema,
                "chased": chased,
                "ret_21": ep.get("ret_21"),
                "excess_21": ep.get("excess_21"),
                "failure": ep.get("failure"),
            })

        res_df = pd.DataFrame(results)
        print(f"\nSuccessfully computed warning signals for {len(res_df)} episodes.")

        if res_df.empty:
            print("No matched rows for warning signals analysis.")
            return

        # Analyze failure rates by warning flags
        warnings_summary = []

        # 1. High ATR
        for label, cond in [("High ATR (>1.3x median)", res_df["high_atr"]), ("Normal ATR", ~res_df["high_atr"])]:
            sub = res_df[cond]
            warnings_summary.append({
                "Warning Factor": label,
                "n": len(sub),
                "Failure Rate (%)": round((sub["failure"] == 1).mean() * 100.0, 2),
                "Mean Excess (%)": round(sub["excess_21"].mean(), 2) if "excess_21" in sub else "N/A",
            })

        # 2. Volume Divergence
        for label, cond in [("Volume Divergence (Vol < 0.7x med)", res_df["vol_divergence"]), ("Normal Volume", ~res_df["vol_divergence"])]:
            sub = res_df[cond]
            warnings_summary.append({
                "Warning Factor": label,
                "n": len(sub),
                "Failure Rate (%)": round((sub["failure"] == 1).mean() * 100.0, 2),
                "Mean Excess (%)": round(sub["excess_21"].mean(), 2) if "excess_21" in sub else "N/A",
            })

        # 3. Chased (>10% above EMA 20)
        for label, cond in [("Chased (>10% above EMA20)", res_df["chased"]), ("Not Chased", ~res_df["chased"])]:
            sub = res_df[cond]
            warnings_summary.append({
                "Warning Factor": label,
                "n": len(sub),
                "Failure Rate (%)": round((sub["failure"] == 1).mean() * 100.0, 2),
                "Mean Excess (%)": round(sub["excess_21"].mean(), 2) if "excess_21" in sub else "N/A",
            })

        summary_table = pd.DataFrame(warnings_summary)
        print("\n" + "="*80)
        print("PICK-DAY WARNING SIGNALS STUDY (21-Session Failure Rates)")
        print("="*80)
        print(summary_table.to_string(index=False))
        print("="*80)

        # Save report
        report_path = TOOLS_DIR.parent / "reports" / "audit" / "pick_day_warning_study_report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_content = f"""# Pick-Day Warning Signals Study Report

Generated on: {pd.Timestamp.now().date().isoformat()}
Dataset size: $n = {len(res_df)}$ evaluated episodes.

## Summary Table by Warning Signal

{summary_table.to_markdown(index=False)}

## Methodology Notes
- **High ATR:** 14-period Average True Range (ATR) relative to price exceeds 1.3$\times$ its 60-session median baseline.
- **Volume Divergence:** Recommendation day volume is $< 0.7\times$ the 20-session median volume (lack of institutional accumulation).
- **Chased:** Recommendation close is $> 10\%$ above the 20-session EMA (`ext_vs_ema20 > 10.0`).
- **Failure Rate:** Share of episodes meeting the audit failure criteria (21-session return $\le -5\%$ or excess return $\le -5\%$ or stop hit first).
"""
        report_path.write_text(report_content, encoding="utf-8")
        print(f"\nReport saved to {report_path}")

    finally:
        conn.close()


if __name__ == "__main__":
    run_study()

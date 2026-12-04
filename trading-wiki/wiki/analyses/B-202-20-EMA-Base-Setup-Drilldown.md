---
title: "B-202 — 20 EMA Base Setup Drill-Down Study"
category: analysis
tags: [b-202, recommendation-audit, scanner-drilldown, ema-base-setup, underperformance, score-band]
created: 2026-11-30
updated: 2026-11-30
sources: 2
related: [reports/audit/2026-11.md, reports/audit/2026-10.md, tools/scanner_templates.py, tools/rec_audit.py, tools/rec_audit_job.py, tools/b202_ema_base_drilldown.py]
---

# B-202 — 20 EMA Base Setup Drill-Down Study

**Pre-registration written before any real-data run.** `tools/b202_ema_base_drilldown.py` does not exist yet. This page fixes how B-202 is measured before any of it is known.

## Gate context

- **Supersedes:** nothing — B-202 is a new study number (next after B-201, the last taken number in Open-Backlog.md). It extends the recommendation audit's per-scanner findings.
- **Linked from:** [[reports/audit/2026-11.md]] and [[reports/audit/2026-10.md]] (both propose "review weight down" for 20 EMA Base Setup), [[tools/scanner_templates.py]] (the detector), [[tools/b202_ema_base_drilldown.py]] (the study script).
- **User's verbatim instruction:** "lets go" — continuing from the pending-enhancements discussion, proceeding with the strongest audit signal.

## Thesis

Both the October and November recommendation audits flag **20 EMA Base Setup** as an underperforming scanner:

| Month | n | median 21d excess | entry-week t | Action proposed |
|-------|---|-------------------|--------------|-----------------|
| October 2026 | 205 | −6.10% | −2.87 | review weight down |
| November 2026 | 42 | −12.35% | −3.82 | review weight down |

The audit only shows the *aggregate* per-scanner number. It does not say *why* this scanner loses: is the score ≥40 firing threshold too permissive? A particular sub-component (candle quality, volume dry-up, range compression, higher lows, breakout volume)? The stop geometry (swing-low over last 10 bars)? The breakout-vs-near-breakout distinction?

B-202 drill-downs the scanner's stored hits to find which slice, if any, is actually worth keeping — or whether the scanner should be down-weighted / retired as the audits propose.

## Data source

`portfolio_db.scanner_run_cache` — one row per (run_date, scanner_name, symbol) with `card_json` serializing the full `scan_ema_base_setup` card: `score` (0–100), `scores_detail` (5 sub-scores), `tags`, `stop`, `target`, `breakout_level`, `ema20`, `rs_raw`, plus the hit's `entry`.

Episodes come from `rec_audit`'s `audit_episodes` table (source "opportunity" includes scanner hits), but the drill-down reads `scanner_run_cache` directly so every stored hit carries its card. For each hit:

- **rec_date** = run_date
- **entry** = next session's open (rec_audit convention: list is made after close; entry is the open of the first session after the recommendation session)
- **forward excess** = stock 21-session forward log return − NIFTY 500 (^CRSLDX) 21-session forward log return over the same dates
- Maturity: need ≥21 bars after entry

## Method (pre-registered)

1. Load all stored "20 EMA Base Setup" hits from `scanner_run_cache` (run_date + symbol + card_json).
2. Skip hits where card_json is missing, `score < 40` (the detector's own firing floor — these never fired live anyway), or price data has <21 forward bars.
3. For each hit, compute 21-session forward excess vs NIFTY 500.
4. Slice and report:
   a. **Score bands:** <60, 60–74, 75–89, ≥90 — n, median excess, t-test vs 0, share of hits.
   b. **Sub-scores:** each of the 5 components (candle_quality, volume_dryup, range_compression, higher_lows, breakout_volume) split at ≥14 ("strong") vs <14 ("weak") — n and median excess each.
   c. **Tag slices:** "Breakout confirmed" vs "Near breakout" vs neither — n and median excess.
   d. **Stop geometry:** stop distance vs ATR (stop = swing_low_stop over last 10 bars; risk = last − stop) — does a wide/narrow stop correlate with outcome? Report median risk% and excess for above/below median risk%.
5. Aggregate headline: overall n, median excess, t-test vs 0, hit rate (excess > 0).

## Decision rule

- If **any score band ≥75** shows median excess > 0 with t < 0.05 and n ≥ 30, the scanner is *not* uniformly bad — keep it but restrict to that band (change the firing threshold from ≥40 to the proven band).
- If **no band** clears positive significant excess, the audit's "review weight down" stands; consider down-weighting or retiring the scanner.
- Report sub-scores and tags descriptively even if no band is significant — they inform a future scanner revision.

## Priors (recorded before the run)

- The scanner is likely *not* uniformly bad: a high-score band (tight candles + volume dry-up + squeeze + higher lows + confirmed breakout) may still work even if the aggregate loses.
- The ≥40 firing threshold is probably too permissive — most hits may cluster at low scores where the setup is weak.
- "Breakout confirmed" (score[4]=20, vol ≥1.5×) likely outperform "near breakout" entries.

## Run

```
py -3.14 -X utf8 tools/b202_ema_base_drilldown.py
```

Output: `CACHE_ROOT/b202_ema_base_drilldown.json` plus console table.

The result goes on `[[analyses/B-202-20-EMA-Base-Setup-Drilldown-Result]]`.

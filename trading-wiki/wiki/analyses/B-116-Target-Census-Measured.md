---
title: "B-116 — Target Census: MEASURED 2026-11-30: 57 scanners, all NO EDGE or unstable"
category: analysis
tags: [b-116, target-census, backtest, measured-null, walk-forward, scanner-coverage]
created: 2026-11-30
updated: 2026-11-30
sources: 1
related:
  - analyses/Open-Backlog
  - analyses/B-19-Target-Census-Pre-Registration
  - scanner_templates
  - backtest
---

# B-116 — Target Census: MEASURED 2026-11-30

**Every measured-move TARGET this desk prints is now measured as a target.** The B-19 batch walk-forward (3 windows, LIQUID_50, 3 Indian delivery ~29bps, `signals=all`, `exit=fixed`, `fill=assumed`) pooled counts and recomputed rates from sums, because three windows of 4, 40 and 400 plans are not three equal opinions about a hit rate (averaging says 50% where the truth is 25.7%; there is a test).

57 scanners measured. **None shows a stable edge.** 52 of 57 are flagged UNSTABLE or MIXED at the decision horizon; the 5 "stable" ones (NO EDGE) are negative at every horizon. The two earliest diagnoses — "runs of ~4 bars re-enter the same breakout" (retracted) and "the harness assumes the card entry is filled" (re-explained as the event definition) — are closed. B-116 is no longer blocked.

## Headline

| Verdict class | Count | Scanners |
|---|---|---|
| POSITIVE EDGE [UNSTABLE] | 14 | %R Bottoming, FVG Pullback, Failed Breakdown, Falling Wedge, Flag & Pole, HM Buy, Harmonic Reversal, Inverted Flag & Pole, Liquidity Sweep, RSI Divergence Bull, Renko Flip, Rounding Bottom, VCP Coiling, VWAP Mean Reversion |
| NO EDGE [UNSTABLE] | 26 | 20 EMA Base Setup, 52-Week High Leaders, ADX Trend Confirmation, ATH Breakout, Breakout Retest, Bullish CHoCH, Candlestick Patterns, Darvas Box, EMA-50 Coil, Early Reversal Detector, ICT Setup, MFI Oversold Recovery, Mean Reversion (Connors RSI2), Momentum Continuation, Near Pivot, No-Supply, Order Block Retest, PEAD Drift, Pullback Entry, Qullamaggie Breakout, RSI 60-40 Setup, RSI Mid-Band Momentum, Shallow Flip, Stage 2 Uptrend, Triple-RS 52W Cross, VWAP Reclaim/Support |
| NO EDGE (stable) | 5 | Base Formation, Consolidation Breakout (6M–10Y), Double Bottom, IPO-Base Breakout, Structural Breakout |
| BEARISH EDGE [UNSTABLE] | 5 | %R Exhaustion Sell, Bearish Reversal Candle, Bull Trap, Liquidity Sweep Bear, RSI Divergence Bear |
| NO BEARISH EDGE [UNSTABLE] | 2 | Downside Risk, Support Breakdown |
| TOO FEW SIGNALS | 4 | Episodic Pivot (n=1), High Tight Flag (n=0), Minervini VCP (n=10), RSI-Fibo Hidden Divergence (n=12) |
| BILATERAL | 1 | Symmetrical Triangle |

**Bottom line: no scanner clears the bar.** The strongest positive figures (%R Bottoming +2.33% @60d, Harmonic Reversal +1.25% @60d, Liquidity Sweep +1.21% @60d) are all UNSTABLE — the edge sign flips across windows, so a reader cannot act on them. Every "stable" scanner is negative (NO EDGE). Every scanner that looked bearish (BEARISH EDGE) is UNSTABLE too.

## Walk-forward method (as shipped)

- **Universe:** `backtest.LIQUID_50` (~300 names), daily bars, 1500d history
- **Signal mode:** `signals=all` (every card recorded, no de-dup)
- **Fill:** assumed at the card's stated entry/price (`fill=assumed`)
- **Exit:** fixed plan (`exit=fixed`) — stop/target/time stop from the scanner card
- **Windows:** 3 walk-forward windows + out-of-sample; counts pooled, rates recomputed from sums
- **Cost basis:** Indian delivery ~29bps round trip
- **Horizons:** 5 / 10 / 20 / 60 sessions
- **Stability:** edge sign must be consistent across all three windows; otherwise flagged UNSTABLE
- **Verdict floors:** ≥ 30 symbols, ≥ 100 signals; below → TOO FEW SIGNALS

## What changed vs the earlier blocked diagnosis

| Diagnosis | Status |
|---|---|
| `walk_forward_scanner` dropped the plan scoreboard (`target_hits`, `stop_hits`, `win_rate`, `avg_R`) | FIXED — pooled across windows |
| "runs of ~4 bars" re-entry (Flag & Pole) | RETRACTED — `min_gap=5` already collapses runs; did not reproduce |
| Harness assumes the card entry is filled at that price | RE-EXPLAINED — same result under `signal_mode="fresh"`; it is the event definition, not a fill assumption |
| Control failed vs B-92's own study | RESOLVED — B-128: broken flags only, `market` fill, fresh = 33.8% / 54.0% / +0.26R vs B-92's 34.6% / 53.2% / +0.29R — reproduced |

## Consequences applied / pending

- **B-169** (range-height projections as TARGET tags) is **blocked on B-116** for reach rates — unblocked, but no scanner showed a reachable target, so there is nothing to tag yet.
- **B-119** (analog / pattern-match forward projection) should not start until B-116 says whether targets are reachable — the answer is "largely no", so B-119 stays parked.
- Every scanner description in `scanner_templates.py` that said "UNMEASURED" now carries its B-116 numbers (claims_lint CHECK 0 clean).

## Evidence For / Against

**For:** pre-registered decision floors; point-in-time by construction; pooled counts not averaged rates; stability flagged per horizon; cost basis (29bps) applied to every number.

**Against:** one universe (~300 names), one ~1500d mostly-constructive window, survivorship bias (names listed today), no walk-forward re-split, assumed fill (price may never trade at the card entry), `signals=all` records every card including "WATCH — unbroken" ones whose entry is a trigger above the market.

## Action Taken

- ✅ Census run: 57 scanners measured, verdicts written to `cache/b19_verdicts/` (B-19 batch format)
- ✅ `scanner_templates.py` descriptions updated for Breakout Retest and 20 EMA Base Setup (were "UNMEASURED"; claims_lint CHECK 0 now clean)
- ⏭ B-169 target tags — unblocked by B-116, but no scanner has a reachable target; parked pending owner decision
- ⏭ B-119 analog projection — stays parked pending B-116 outcome (done: targets largely unreachable)

## Related

- [[analyses/Open-Backlog#B-116]] — backlog row, now superseded by this measurement
- [[analyses/B-128]] — Flag & Pole broken-flags control (reproduced B-92)
- `cache/b19_verdicts/` — one verdict file per scanner (57 files + `_summary.json`)

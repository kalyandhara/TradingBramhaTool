---
title: "ADX + DI Cross + EMA 50 — Test Design (pre-registered)"
category: analysis
tags: [pre-registration, adx, di-cross, ema-50, edge]
created: 2026-12-11
updated: 2026-12-11
sources: 1
related: [concepts/ADX, concepts/EMA, analyses/Chart-Tour-Base-Rates-Result]
---

# ADX + DI Cross + EMA 50 — Test Design (pre-registered)

**Written before any real-data run of `tools/adx_di_ema50_study.py`.**

Origin: an infographic the owner shared on 2026-12-11. Its bullish rule is ADX(14)
above 20 and rising, +DI crossing above −DI, and price above EMA 50. The bearish
rule mirrors it.

## Events

ADX usually rises after the cross, so demanding all three on one bar fires almost
never ([[concepts/ADX]]: n = 6). The infographic itself shows the entry after the cross.

- **Bull:** +DI crossed above −DI on this bar or within the previous 10 bars and has
  stayed above; ADX > 20 and above the prior bar; close > EMA 50. The event is the
  **first** bar where all hold. One event per cross.
- **Bear:** the mirror, with close < EMA 50.
- ADX/DI is the desk's own `scanner_templates._adx_di_series`. Everything is known at
  the event bar's close. The first 100 bars of each stock are skipped.
- The stock's 20-day median turnover must be at least Rs 5 crore on the event bar.

## Outcome

Buy at the next open, sell at the open `h` sessions later. **Excess** = that return
minus the equal-weight mean of every eligible stock over the same dates. A forward
window holding a one-day close move above 50% is treated as bad data and dropped, for
events and for the baseline alike.

`h = 20` decides. 5, 10 and 60 are reported only.

## Panels

- **Main:** the stored NIFTY 500 frames, 2020-10 to 2026-10.
- **Check:** the stored deep history, every bar before 2020-10-01. No shared dates.

## Statistic

Mean excess per event date, averaged over dates. The p-value is two-sided from
rotation: every event moves by the same number of sessions (circular, every third
shift, at least 60 from zero), which keeps which stocks fire together and breaks only
the timing. Holm over the two primary tests.

| Verdict | Rule |
|---|---|
| **WORKS (bull)** | Main excess minus cost > 0, Holm p < 0.05, and the Check panel's excess minus cost > 0 |
| **WORKS (bear)** | Main excess < 0, Holm p < 0.05, and Check excess < 0 (a warning, not a short trade) |
| **BACKFIRES** | Holm p < 0.05 with the opposite sign |
| **NO EDGE** | anything else |
| **TOO FEW** | under 300 events or 100 event dates in Main |

Cost is `backtest.COST_INDIAN`, round trip.

## Reported only, cannot change the verdict

The bare cross; the cross and ADX without EMA 50; all three on one bar; ADX > 25.

## Before the real run

A planted +2% effect must be found, a no-effect panel must come back NO EDGE, and
cutting off later bars must not change any event.

## Prior

NO EDGE for both. The bare cross lost money, and the confirmed ADX state was ordinary
on the 300-stock panel.

## Limits

Both panels hold today's listed names, so companies that failed are missing. That
flatters bullish results and hides the worst bearish ones, more so in the Check panel.

---
title: "ADX + DI Cross + EMA 50 — Result: no edge either way"
category: analysis
tags: [result, adx, di-cross, ema-50, null]
created: 2026-12-11
updated: 2026-12-11
sources: 1
related: [analyses/ADX-DI-EMA50-Cross-Pre-Registration, concepts/ADX, analyses/Chart-Tour-Base-Rates-Result]
---

# ADX + DI Cross + EMA 50 — Result

**Run 2026-12-11**, rules fixed first in [[analyses/ADX-DI-EMA50-Cross-Pre-Registration]].
Tool: `tools/adx_di_ema50_study.py`. Excess is against the equal-weight eligible
universe over the same dates, entered at the next open, before costs (0.29% round trip).

| Side | Panel | Events | 5d | 10d | **20d** | 60d | Rotation p (20d) |
|---|---|---|---|---|---|---|---|
| Bull | Main 2020-26, 492 stocks | 6,755 | -0.14 | -0.07 | **-0.14** | -0.12 | 0.60 |
| Bull | Check 2006-20, 326 stocks | 5,097 | -0.17 | -0.13 | **-0.17** | +0.24 | 0.61 |
| Bear | Main | 5,218 | -0.21 | -0.39 | **-0.53** | -1.12 | 0.074 (Holm 0.15) |
| Bear | Check | 4,558 | -0.15 | -0.29 | **-0.11** | -0.91 | 0.85 |

**Verdict: NO EDGE for both.** After the bull setup a stock beat the universe average
44.6% of the time at 20 days; an ordinary stock-day did so 44.5% of the time.

- **The bear setup leans the right way** (below average at every horizon in both
  panels) but is inside what random timing produces, and the Check panel shows almost
  nothing at 20 days. The 60-day figures were not tested for significance.
- **The bare DI cross** was below average on the bull side in both panels: -0.29% and
  -0.30% at 20 days, p 0.08 and 0.15. Not significant, same direction as [[concepts/ADX]].
- **EMA 50 adds almost nothing.** It removes under 5% of events, because a stock whose
  +DI leads with ADX rising is nearly always above it already.
- **ADX above 25** does not rescue it: +0.09% Main, -0.39% Check.
- **All three on one bar** flips sign between panels (-0.95%, +0.97%) on 347 and 218 events.

## Limits

Today's listed names only, so failed companies are missing. That flatters the bull
side, which still showed nothing, and can hide the worst bear outcomes. Eight of the
500 Main names had no usable history.

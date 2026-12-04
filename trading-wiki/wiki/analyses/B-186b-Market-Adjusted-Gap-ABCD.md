---
title: "B-186b — Market-Adjusted Re-Test of Gap-Up and AB=CD Edges"
category: analysis
tags: [pre-registration, b-186b, chart-tour, base-rate, market-adjusted, date-clustered, circuit-locked, earnings-control, gap-up, abcd]
created: 2026-11-30
updated: 2026-11-30
sources: 1
related: [analyses/Chart-Tour-Base-Rates-Result, analyses/Chart-Tour-Base-Rates-Pre-Registration, tools/b186b_market_adjusted, analyses/Open-Backlog]
---

# B-186b — Market-Adjusted Re-Test of Gap-Up and AB=CD Edges

**Written before any real-data run. No real-data run has been made at the time of
this commit.** `tools/b186b_market_adjusted.py` does not exist yet. This page
fixes how B-186b is measured before any of it is known.

## Thesis (what we are testing, and why it is a new pre-registration)

B-186's tour base rates labelled `gap_up` EDGE (+2.89% @20d, Holm p 2.5e-13) and
`abcd` EDGE (+1.18% @20d, Holm p 0.017). The result page flagged three threats to
credibility (review I-2):

1. **Clustered events.** On index-wide gap days dozens of names fire on the same
   date. The per-symbol t-test treats dependent stocks as independent, so p-values
   are optimistic and gap up's 2.5e-13 "is not credible at face value."
2. **Upper circuits.** A gap up whose low never trades back is often locked at
   the upper price band — that close can't be bought, and part of next day's
   continuation is mechanical.
3. **News / earnings match.** Post-earnings drift could explain gap-up
   continuation; no news-matched control exists.

Switching method now would be post-hoc, so this is a **new pre-registration**
that keeps the same panel and detectors but changes the statistic:

- **Market-adjusted excess:** stock forward log return − NIFTY forward log return over the same horizon (removes regime drift instead of subtracting each stock's own mean forward return).
- **Date-clustered standard errors:** aggregate to the date level and t-test across dates (df = #dates − 1) — the decision statistic.
- **Circuit-locked exclusion:** drop gap-up event bars that look locked at the upper band.
- **Earnings-matched control for gap-up:** split gap-up events into within ±3 sessions of an earnings announcement vs not, to separate a genuine gap phenomenon from post-earnings drift.

## Detectors

Only two: `gap_up` and `abcd`, from `chart_tour.DETECTORS`.

- `gap_up` — unfilled gap ≥ 3% within the last 10 bars, tone "up". Same detector
  as B-186, thresholds verbatim.
- `abcd` — bullish AB=CD (B-132's scanner set, stop D − 2 × ATR14), tone "up".

## Panel

`nse_universe.symbols("nifty500")[:300]`, fetched via `crt_sweep_overlap._fetch`
(yfinance `{symbol}.NS`, last ~1500 days), evaluated on the last 750 daily bars
(EVAL_BARS). This is the B-165 / B-182 panel — the same panel B-186 used, so the
two runs are directly comparable. NIFTY (^NSEI) forward returns come from
`yfinance` live download over the same date span.

## Event (same as B-186, point in time)

The first bar on which the card would have been visible, computed using only the
bars up to that one (each evaluation sees a trailing 260-bar window):

- `gap_up`: the bar the gap opens on; unfilled means no later-or-same bar's low reaches the prior close.
- `abcd`: the bar pattern D completes (per `scanner_templates.scan_harmonic_reversal`).

A state card counts when it turns on, and not again within 20 bars. `gap_up` and
`abcd` are both "dated" (not state) detectors.

## Outcome (changed from B-186)

For each event at bar i over horizon h ∈ {5, 20, 60}:

`excess[i, h] = stock forward log return(h) − NIFTY forward log return(h)`

Directional cards are sign-aligned to their tone (both are "up", so no sign flip).
B-186 subtracted the *stock's own mean forward return*; B-186b subtracts the
*market return* so that index-wide gap days (regime drift) cannot manufacture a
spurious edge. All returns gross of costs.

## Circuit-locked exclusion (gap_up only)

Drop a gap_up event bar if it looks locked at the upper band:

- `close >= high * 0.9999` (no trade printed above the close), AND
- `(high - low) / prev_close < 0.01` (tiny range — no real intraday trade), AND
- gap ≥ 3% (already true by detector).

Record how many events are dropped; report the count alongside the result. A
locked bar's close can't be bought, so part of the next day's continuation is
mechanical — excluding it tests whether the edge survives investable bars.

## Statistic (changed from B-186 — date-clustered)

Per detector and horizon:

1. Group events by event date.
2. For each date, compute the cross-sectional mean `excess` across all events
   that date → one observation per date.
3. One-sample t-test across dates (df = #dates − 1) against 0.

This is the **decision statistic** at the 20-session horizon; 5 and 60 reported.
Also report the old per-symbol t-test (as B-186 did) for comparison, so the
effect of clustering is visible.

## Earnings-matched control (gap_up only)

Split gap_up events by whether the event date is within ±3 sessions of an
earnings announcement for that stock (from `earnings_calendar` cache, keyed by
symbol → events[] with date). Report mean20 and t-test for:

- (a) near-earnings gap-ups, and
- (b) non-earnings gap-ups.

If non-earnings gap-ups still edge positive at 20d, the effect is a genuine gap
phenomenon, not post-earnings drift.

## Labeling (same rule as B-186)

Both detectors form one family; Holm-corrected at α 0.05 across the two
detectors (the decision p is the date-clustered p at 20d).

| Label | Rule |
|-------|------|
| `EDGE` | ≥ 30 names and ≥ 100 events; Holm p < 0.05; mean > 0 |
| `INVERTED` | the same, but mean < 0 |
| `ORDINARY` | floors met, nothing significant |
| `TOO_FEW` | floors not met |

(Thirds check is dropped here — date clustering already addresses the regime
drift concern that thirds were a proxy for.)

## Confirmatory panel

Per B-186's pre-registration, any EDGE label gets a confirmatory re-run on the
fresh panel `nifty500[300:500]` before it is trusted. B-186b's `run` below
writes the main panel; the confirm panel is a separate run if anything comes out
EDGE.

## Run

```
py -3.14 -X utf8 tools/b186b_market_adjusted.py --panel 300
```

Output: `CACHE_ROOT/b186b_market_adjusted.json` (cache root default:
`%LOCALAPPDATA%\TradingBramha\cache`), plus a console table:
detector, n_events, n_dates, mean20 (market-adj), date-clustered t, date-clustered
p, per-symbol p, circuit-locked dropped, earnings/non-earnings split, label.

The result goes on `[[analyses/B-186b-Market-Adjusted-Gap-ABCD-Result]]`.

## Priors (recorded before the run)

- **gap_up's 2.5e-13 per-symbol p is expected to collapse under date clustering.**
  Index-wide gap days move dozens of names together; once aggregated to the date
  level, the effective sample is #dates not #names. We expect a much larger p
  (possibly non-significant).
- **abcd's +1.18% @20d may survive market adjustment.** AB=CD is stock-specific
  (a pattern completion), not an index-wide regime event, so subtracting NIFTY
  should leave most of the signal intact.
- **Circuit-locked exclusion should drop a non-trivial share of gap_up events.**
  If most gap_up events are upper-circuit bars, the "edge" was largely
  uninvestable continuation anyway.
- **The earnings control should show near-earnings gap-ups dominate.** If
  non-earnings gap-ups are flat, post-earnings drift is the explanation.

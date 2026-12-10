---
title: "Wickline vs the Multi-Chart tool, and which code backtest cases can trust (2026-12-10)"
category: analysis
tags: [charting, gap-analysis, backtest, recommendation-audit, data-integrity, test-plan, replay]
timeframe: build-plan
created: 2026-12-10
updated: 2026-12-10
sources: 1
related:
  - sources/GitHub-keptaduona-wickline
  - analyses/Backtest-Harness
  - analyses/Recommendation-Audit-Roadmap
  - analyses/Plan-Odds-Baseline-Robust
  - analyses/Open-Backlog
---

# Analysis: Wickline gap analysis and backtest-case audit

**Status:** D1, D2 and D3 fixed in code on 2026-12-10 (see [Outcome](#outcome-d1d3-fixed-2026-12-10)); D4-D7 open. Parts 1-2 describe the code before the fix. Source: [[sources/GitHub-keptaduona-wickline]] (commit `e237ccb`, MIT).

## Conclusion

1. **Build test cases on our own harness, `tools/backtest.py`.** Take the *scenarios* from
   Wickline's test file, not its engine. Use the Recommendation Audit as a *dataset* only
   after the fixes below.
2. **Fix the audit's data first.** Five August run dates stored prices belonging to other
   stocks. They supply 332 of the 610 matured picks.
3. **From Wickline, take step-by-step replay first**, then a few small chart controls.
   Skip its script editor, its 100 indicators and its data feeds.

## Part 1: which code is reliable?

| | Wickline `backtest.js` | Our `backtest.py` | Our `rec_audit.py` |
|---|---|---|---|
| What it answers | One strategy, one symbol | Do a scanner's signals beat a random entry? | What happened to the picks we really made? |
| Entry | Next open | Next open; plan fill is `assumed`, `market` or `touch` | Next open |
| Stop and target in one bar | Stop first | Stop first | Labelled `ambiguous`, counted as stop |
| Gap past a stop or target | **Fills at the open (correct)** | Fills at the level (wrong) | Label only; `rec_audit_replay` uses the open (correct) |
| Costs | One flat % each side | NSE delivery model (STT, GST, stamp) | None |
| Baseline, p-value, walk-forward | **None** | All three | Benchmarks, entry-week t |
| Look-ahead safety | **Not enforced** (see below) | Scanner only receives bars up to the signal | Entry is after the pick |
| Verdict | **Source of scenarios** | **Reference engine** | **Dataset, after repair** |

**Why not Wickline's engine** (from reading the code; it was not run):
- Scripts receive the whole price array, so a rule can read tomorrow's bar. Only the order fill is protected.
- `ta.pivothigh` / `ta.pivotlow` mark the pivot on its own bar, although it is only knowable `right` bars later (`indicators.js:373`). The README doesn't warn about it. A strategy using them sees the future.
- Intraday Yahoo bars are cleaned using the 5 bars on *each side* (`clean-bars.mjs`), so past bars are altered using later ones.
- Sharpe is annualised with 365 days. For daily stock bars that overstates it by about 20% (√(365/252)).

**Our own test suites pass** (the backtest, audit, replay and re-score files, not the full suite). The
defects below are cases no test covers.

## Part 2: defects found in our code and data

Measured read-only on `rec_audit.db` and `trading_bramha.db`, as of 2026-12-09. Ordered by impact.

### D1. Five August run dates hold other stocks' prices (high)

On 2026-08-03, ABDL and APOLLOPIPE are both stored with a close of 522.549988. AWL is stored at
1,505.70 when it traded at 190.30.

| Run date | Picks | Picks sharing an identical close with another symbol |
|---|---|---|
| 08-03 | 100 | 62 |
| 08-05 | 78 | 35 |
| 08-09 | 100 | 61 |
| 08-13 | 71 | 28 |
| 08-14 | 32 | 7 |
| the other 65 run dates | | **0** |

- **231 of these dates' audited picks** are more than 10% away from that stock's real close.
- **What it means:** these names were probably scored on another company's chart. They don't test the screener.
- **Likely cause, not proven:** `yf.download` called from several threads. `data_source.py:148` documents
  this exact symptom and locks against it. `screener_pipeline.fetch_ohlcv` has no lock, and
  `opportunity_hub.build_constituent_table` still calls it from a thread pool. It has not recurred since
  08-14, but nothing would detect it if it did.

Effect on the headline (21 sessions, excess vs NIFTY 500):

| Sample | n | Median excess | t per pick | t per entry week | Target first |
|---|---|---|---|---|---|
| As reported | 610 | +0.27% | 2.49 | −0.51 | 32.3% |
| Without the five dates | 278 | **−0.06%** | **−0.40** | −0.48 | **24.2%** |
| Only the five dates | 332 | +1.07% | 4.10 | 0.28 | 42.9% |

> [!key-insight] The published conclusion survives; the slices may not
> "No significant edge" was already the entry-week reading, and it still holds. But the positive per-pick
> t came entirely from the contaminated dates. The family, sector and rank slices, and the 18 logged
> proposals, were computed on the same rows and need a re-run before anyone acts on them.

### D2. `plan_outcome` scores plans that could not be traded (high)

`rec_audit.plan_outcome` never looks at the entry price or the side.

- **Entry already past a level.** 79 of 468 long shortlist plans: 46 opened at or below the stop and 33 at or
  above the target. The 33 count as wins. 61 of the 79 come from D1 rows; 18 are genuine.
- **Short plans are scored as longs.** 1,026 raw-scanner plans have the stop above the target
  (Support Breakdown 804, Inverted Flag & Pole 129, RSI Divergence Bear 50, VWAP Mean Reversion 34,
  Harmonic 9). 900 are labelled `ambiguous`, which counts as a stop.
- **Effect:** for raw scanner hits, target-first moves from 32.6% to 38.9% when only tradable long plans are counted.

### D3. Plan levels are not adjusted for splits and bonuses (medium)

Bars are re-downloaded fully adjusted on every run, but a pick's entry, stop and target stay at the old
price. TECHM's 1:1 bonus turned a ₹1,601 stop into an instant "stop hit" on a ₹907 stock, on both its
picks. PASHUPATI has the same fault. The 35% jump check can't see it, because adjusted bars have no jump.

### D4. Over half of recent picks were scored on the previous session's bar (medium, cause not traced)

Since 08-20, 283 of 517 stored closes match the session *before* the pick date, and 197 match the pick
date. Returns are still honest, because entry comes later. But the list is a day staler than it says, and
Pick Replay's "before" panel shows a bar the desk hadn't used.

### D5. The harness fills a gapped stop at the stop price (low today)

| Case (entry 100) | Now | Correct |
|---|---|---|
| Long, stop 95, next bar opens 90 | −1.0R | −2.0R |
| Long, target 110, next bar opens 115 | +2.0R | +3.0R |
| Short, stop 105, next bar opens 112 | −1.0R | −2.4R |

**Measured size: about −0.004R per trade** on 389 shortlist plans and −0.006R on 4,791 scanner plans. Only
3–5% of stops gapped. So no published verdict is likely to change on this alone. Tight-stop scanners
could be hit harder; that wasn't measured separately.

### D6. "Before pick" panel can show hindsight (medium)

`RPM.cutBars` cuts the candles, so browser-side indicators are clean. Server overlays (Order Blocks, VCP,
Trendlines, Projection and the other pattern routes) fetch the full history, and no route accepts an end date.
Ticking one in the "before" pane draws zones built from later bars. Found by reading the code, not by
comparing the two drawings on screen.

### D7. Significance is still overstated in two places (low)

- The harness t-test treats every signal as independent, though many fire on the same days.
- The audit's entry-week t is better, but 21-session windows from neighbouring weeks overlap by about
  three-quarters, so 15 weeks is nearer to 4 independent readings.

Both errors make a result look *more* certain than it is. The desk's "no stable edge" findings are
therefore safe.

## Part 3: test plan

Each layer gates the next. Layers 1–3 need only synthetic bars, so they can run offline.

### Layer 0: data gate (run on real stored data, before every audit)
| ID | Case | Pass |
|---|---|---|
| DI-1 | Two symbols share an identical close on one run date | Flag both; fail the run above 3 pairs |
| DI-2 | Stored close vs that symbol's own bar | Within 1%, after adjusting for splits; otherwise `data_suspect` |
| DI-3 | Date of the last bar used | Stored with the pick, and equal to the expected session |
| DI-4 | Threaded fetch with a fake downloader returning symbol-specific prices | Each symbol gets its own prices |

The limits in DI-1 and DI-2 are starting values, not measured ones.

### Layer 1: fills (`test_backtest_gap_fills.py`; scenarios adapted from Wickline's `backtest.test.mjs`)
| ID | Case | Expected |
|---|---|---|
| F-1 | Long, gap below stop | −2.0R |
| F-2 | Long, gap above target | +3.0R |
| F-3 | Short, gap above stop | −2.4R |
| F-4 | Stop and target in one bar | Stop |
| F-5 | Opens above target, then falls through stop in the same bar | Target, at the open |
| F-6 | Trail ratchets to 114, next bar touches 112 | Exit 114 |
| F-7 | Trail in force, next bar opens below it | Exit at that open |
| F-8 | Entry bar itself | No gap rule applied: the fill is already that bar's open |
| F-9 | Same plan long and mirrored short | Equal R before costs |

F-4 exists today. Add the gap rule as an option that the result reports, with the old behaviour as default,
as `fill_model` and `exit_model` already do. **Change `plan_baseline.null_plan_odds` in the same commit.** It
copies the harness's fill rule on purpose, and the placebo is only fair while both match.

### Layer 2: recommendation audit (`test_rec_audit_plan_validity.py`)
| ID | Case | Expected |
|---|---|---|
| A-1 | Entry opens at or past the target | `not_tradable`, outside the rate |
| A-2 | Entry opens at or past the stop | `not_tradable` |
| A-3 | Short plan, price falls to target | `target_first` |
| A-4 | 1:1 bonus after the pick | Levels halve; outcome unchanged |
| A-5 | Dividend adjustment under 1% | Outcome unchanged |
| A-6 | All returns, with and without future bars appended | 5- and 21-session values identical |

### Layer 3: the three engines must agree
Feed the same bars and plan to `backtest._simulate_plan`, `rec_audit.plan_outcome` and
`rec_audit_replay.replay_frame`. The label, session number and exit price must match. This is the test that
would have caught D2 and D5, since the replay already had the right gap rule.

### Layer 4: no hindsight
- **Chart:** cut the bars at day *t*, then compute each overlay; repeat with full history. Marks up to *t* must
  match. Pattern routes need an `as_of` parameter first.
- **Rules:** keep the existing full-history vs cut-history parity test in `test_rule_engine.py`.

### Layer 5: measurement, only after 0–4 pass
1. Re-run the audit with the five dates excluded, and keep them visible as a named exclusion.
2. Re-issue the 18 proposals from the clean rows.
3. Pre-register before looking: 21-session excess vs the equal-weight NIFTY 500, grouped by entry week with
   overlap-adjusted errors (Newey-West, 4 lags), n ≥ 30.
4. **Expect no verdict yet.** 132 matured picks have clean data and a full plan, all from a few months.

## Part 4: chart gap analysis

Checked in `chart_dashboard.html`, not assumed. **Ours is ahead** on structure (order blocks, sweeps, FVG,
Elliott, harmonics, VCP), session volume profile, TPO, Gann/FLD cycles, event markers, the chart tour and
NSE option walls. Wickline is ahead on chart handling.

| Feature | Wickline | Ours today |
|---|---|---|
| Replay | Any symbol, step / play 0.5–10×, random start | Fixed before/after view of an audited pick |
| Log / percent scale | Yes | **No** |
| Crosshair, symbol, timeframe sync between charts | Yes | Crosshair reaches a chart's own sub-panes only |
| Measure (% / bars / time) | Shift-click | **No** |
| Undo / redo | 100 steps, any change | Undo removes the newest drawing; erase and clear can't be undone |
| Ratio charts (`A/B`) | Yes | RS vs benchmark pane only |
| Anchored VWAP | You click the anchor | Automatic anchor only |
| Fixed-range volume profile | You drag the range | Visible range, session |
| Alerts from the chart | Click a price | `alert_watcher` exists, but nothing on the chart creates an alert |
| Named layouts, indicator sets | Yes | Last state only |
| Backtest trades on the chart | Markers, entry-exit lines, click to jump | Reports only |

### Recommended, in order

Sizes are estimates: S is about a session, M is several.

| # | Feature | Why it earns its place | Size |
|---|---|---|---|
| 1 | **Step replay on any chart** | Practice reading without hindsight, and the best way to check a detector by eye. Extends `replay_mode.js`. **Must fix D6 first**, or it will teach from leaked zones | M |
| 2 | **Harness trades on the chart** | `keep_trades=True` already returns the trades. Seeing them makes faults like D1 and D5 visible | M |
| 3 | **Log scale** | Multi-year NSE charts are distorted without it. Needs a check that canvas overlays still line up | S |
| 4 | **Measure tool and real undo** | Daily friction; the erase button currently loses work | S |
| 5 | **Crosshair and symbol sync** | Makes the 2–8 pane grid useful for multi-timeframe reading | S |
| 6 | **Click-to-anchor VWAP, drag-range profile** | Both calculations exist; only the user's choice of range is missing | S–M |
| 7 | **Ratio chart** (stock ÷ NIFTY or sector) | Fits sector-rotation work. Write a small parser; never `eval` | M |
| 8 | **Alert from a price line** | Connects the chart to the alert bot we already run | M |

**Design ideas worth copying:** hiding the future while you choose a replay start; an eye button per
indicator line, so one can be hidden without removing it; clicking a trade in a list to jump to it.

**Skip:** script editor and community scripts (running strangers' code, and `rule_engine.py` covers rules);
more indicators (ours lack evidence, not number); options, news and heatmap (US-centred, and the desk has
its own); paper trading (the Recommendation Audit already tracks picks forward); moving to Lightweight
Charts v5 just for this (a large change with no user gain).

**Licence:** MIT, so code may be reused if the copyright notice is kept. Our chart uses library v4.1.3 and
Wickline v5, so plan to re-implement chart-facing parts, not paste them.

## Suggested order of work
1. Layer 0 plus the D1 exclusion, then D2 and D3. Re-run the audit.
2. Layers 1 and 3 with the D5 fix.
3. `as_of` on the pattern routes (D6), then chart items 1 and 2.
4. Chart items 3–5 as one small batch.

## Outcome: D1-D3 fixed (2026-12-10)

Re-run on copies of the live databases, as of 2026-12-09. The live audit changes once this branch is merged.

| Shortlist, 21 sessions | Before | After |
|---|---|---|
| Matured picks | 610 | 325 |
| Median excess vs NIFTY 500 | +0.27% | +0.04% |
| t per pick / per entry week | 2.49 / −0.51 | −0.35 / −0.51 |
| Target first | 32.3% | 21.4% (123 plans) |

- **D1:** a run date where 4 or more picks share a close with another stock is excluded from every source (335
  shortlist picks, 63 scanner hits). 325 is more than the 278 above because a stock listed again on a good
  date now counts as its own pick.
- **D1 cause, stronger evidence:** yfinance 1.6.0 was installed on 2026-08-22, eight days after the last bad
  run. It gives each download its own storage; older versions shared one. Still inferred, as the old version
  wasn't re-tested. Downloads now also take one process-wide lock (`yf_lock.py`), about 0.15 s per stock.
- **D2:** `not_tradable` and short plans are handled. **D3:** levels follow Yahoo's recorded splits; a plan whose
  stored close is still over 10% off the stock's price is `bad_levels`. Neither counts in a rate.
- **Proposals:** 4 of the 13 pending ones no longer clear the bar and become `withdrawn`. Of the 5 already
  **accepted**, only *20 EMA Base Setup → down* still holds (t −3.29). On clean data rank 1-5 has a median of
  −3.20% (t −0.13), against an accepted "weight up". Accepted rows were left for the owner.
- Bearish scanners were still scored as buys at this point; fixed the same day, next section.
- Tests: `tools/test_rec_audit_plan_validity.py`. DI-2 and DI-3 are only partly covered (by `bad_levels`).

## Outcome: bearish signals judged by direction (2026-12-10, `Trading_Bramha-dxj`)

Stored returns stay price facts. `rec_audit.directional` flips them wherever a signal is judged, using a new
`side` per scanner hit: long, short, or neutral (never judged). The side comes from the desk's risk and neutral
lists, then the card's own direction, then its levels. Shortlist results are unchanged.

| Bearish scanner, 21 sessions | n | vs NIFTY 500 | entry-week t | t vs equal-weight | t vs Smallcap |
|---|---|---|---|---|---|
| Downside Risk | 1,832 | +1.12% | 2.52 | 0.67 | 0.37 |
| Bearish Reversal Candle | 113 | −0.37% | 2.73 | 0.41 | −0.10 |
| Inverted Flag & Pole | 86 | +2.80% | 4.24 | 0.66 | −0.04 |
| Liquidity Sweep Bear | 61 | +3.85% | 4.00 | 0.92 | 0.31 |
| All bearish hits | 2,906 | +1.08% | 1.58 | −0.38 | 0.00 |

- Here + means the stocks lagged. These four proposals were "weight down"; they are now "weight up".
- **Neither direction is evidence of skill.** No result clears 2 against the equal-weight or smallcap benchmark:
  the average stock lagged NIFTY 500 in this period, so almost any bearish call looks right and any bullish one
  wrong. The five remaining bullish "weight down" scanner proposals fade the same way (t −0.5 to −1.3).
- **Rule tightened the same day (`Trading_Bramha-oa7`):** a proposal now needs |t| ≥ 2 against both NIFTY 500 and
  the equal-weight NIFTY 500, with each median on the same side as its t. No equal-weight reading, no proposal.
  Scanner proposals go from nine to none. One survives on the shortlist, *20 EMA Base Setup → down* (n 71,
  t −3.29 and −2.06), which the owner had already accepted. It only just clears, out of many slices tested.
- Tests: `tools/test_rec_audit_direction.py`.

## Limits of this review
- Wickline was read, not run, and neither were its tests. Feature claims come from its README and source.
- D1's cause is inferred and D4's is unknown, as marked.
- The D5 size uses stored plans over about four months in one market regime.

## Related Pages
- [[analyses/Backtest-Harness]]
- [[analyses/Recommendation-Audit-Roadmap]]
- [[analyses/Plan-Odds-Baseline-Robust]]
- [[sources/YT-MultiChart-TradingView-Alternative]]

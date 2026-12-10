---
title: "GitHub — keptaduona/wickline (open-source charting platform)"
category: source
tags: [charting, lightweight-charts, backtest, bar-replay, drawing-tools, javascript, github]
created: 2026-12-10
updated: 2026-12-10
sources: 1
related:
  - analyses/Wickline-Gap-Analysis-and-Backtest-Audit
  - sources/YT-MultiChart-TradingView-Alternative
  - analyses/Backtest-Harness
---

# Source — GitHub: keptaduona/wickline

## Metadata
- **URL:** https://github.com/keptaduona/wickline
- **Read at:** commit `e237ccb` (2026-12-09), version 0.1.24
- **Licence:** MIT. Reuse is allowed if the copyright notice is kept
- **Stack:** plain JavaScript, Lightweight Charts v5.3, Node server, Electron desktop app
- **Method:** README and source read. Neither the program nor its tests were run

## Key Takeaways
- A general charting app: crypto and stocks, about 100 indicators, drawings, replay, paper trading, backtesting.
- **Its strength is chart handling**: step replay, log scale, synced panes, measure, undo/redo, ratio charts.
- **Its backtest fill rules are sound and covered by tests**: next-open entry, stop first when a bar touches both, gaps filled at the open.
- **Its backtester is not a research tool.** It has no baseline, no significance test and no walk-forward, and covers one symbol at a time.

## Detailed Notes

### Files worth knowing
| File | Use to us |
|---|---|
| `test/backtest.test.mjs` | Hand-checked fill scenarios to adapt into our tests |
| `public/js/backtest.js` | Reference for gap fills and trailing stops |
| `public/js/chart-view.js` (from line 2272) | Replay: choose a start, step, play, random start |
| `public/js/measurement.js`, `shift-measure.js` | Measure tool (about 150 lines) |
| `public/js/formula.js` | Ratio-chart parser that avoids `eval` |

### Look-ahead risks in its backtests
- Scripts receive full arrays, so a rule can read future bars.
- `ta.pivothigh` / `ta.pivotlow` mark the pivot bar itself, before it could be known.
- Intraday Yahoo bars are cleaned using neighbours on both sides.

Separately, Sharpe uses 365 days a year, which inflates daily stock results by about 20%.

## Actionable Insights
See [[analyses/Wickline-Gap-Analysis-and-Backtest-Audit]] for the ranked features, the test plan, and the
defects the comparison exposed in our own audit data.

## Contradictions with Existing Wiki
> [!contradiction] Stop fills
> [[analyses/Backtest-Harness]] describes a stop-or-target simulation that fills at the level. Wickline fills a
> gapped stop at the open, and so does our own `rec_audit_replay`. The open is the realistic price. The measured
> effect on stored plans is small (about −0.004R).

## Pages Updated
- Created: [[analyses/Wickline-Gap-Analysis-and-Backtest-Audit]]
- Updated: [[analyses/Recommendation-Audit-Roadmap]], [[analyses/Backtest-Harness]], `index.md`, `log.md`

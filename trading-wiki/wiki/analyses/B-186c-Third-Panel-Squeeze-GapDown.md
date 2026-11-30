---
title: "B-186c — Third-Panel Test of Squeeze and Gap-Down Leads"
category: analysis
tags: [b-186c, chart-tour, base-rate, third-panel, squeeze, gap-down]
created: 2026-11-30
updated: 2026-11-30
sources: 1
related: [analyses/Chart-Tour-Base-Rates-Result, analyses/Open-Backlog, tools/tour_base_rates, tools/b186c_third_panel]
---

# B-186c — Third-Panel Test of Squeeze and Gap-Down Leads

**Pre-registration written before any real-data run.** `tools/b186c_third_panel.py` does not exist yet. This page fixes how B-186c is measured before any of it is known.

## Thesis (what we are testing, and why it is a new pre-registration)

B-186's Chart Tour base rates labelled most cards ORDINARY, but left two **exploratory leads** — significant on the fresh panel only, not yet promoted:

- **squeeze → smaller moves:** INVERTED on the fresh panel `nifty500[300:500]` (−0.79 pts @20d, Holm p 0.0008). Main panel gave the same sign (−0.45 pts, p 0.008) but not Holm-significant.
- **gap_down → bounce:** INVERTED on the fresh panel — stocks outperformed by 1.54% over 20d (same sign as main panel −0.77%, p 0.04).

These are **fresh-panel-only leads**, shown as ordinary until tested on a panel disjoint from both B-186 panels. `nifty500[:300]` and `nifty500[300:500]` exhaust NIFTY 500 (500 names), so there is no third slice of it — the third panel must come from a different universe.

Switching panel now would be post-hoc *if* we then labelled from it, so this is a **new pre-registration** that fixes the panel, detectors, and statistic before any run on the third panel.

## Detectors

Only two, from `chart_tour.DETECTORS`:

- `squeeze` — Bollinger(20,2) band width within 5% of its 126-session minimum. Kind: `state`, claim: `magnitude`, tone: `neutral`. Counts when it turns on (refractory 20 bars), not every bar it stays on.
- `gap_down` — unfilled gap ≥3% down within the last 10 bars. Kind: `dated`, claim: `directional`, tone: `down`.

Same detectors and thresholds as B-186, verbatim.

## Panel

**Third panel = `nifty_total_market` names not in `nifty500`** (~251 names, disjoint from both `nifty500[:300]` and `nifty500[300:500]`), fetched via `crt_sweep_overlap._fetch` (yfinance `{symbol}.NS`, last ~1500 days), evaluated on the last 750 daily bars (EVAL_BARS).

## Outcome (same as B-186)

Per `tour_base_rates.symbol_events`, for each event at bar i over horizon h ∈ {5, 20, 60}:

`excess[i, h] = stock forward log return(h) − stock's own ordinary forward return(h)`

- `squeeze` (magnitude claim): `|return| − ordinary |return|`.
- `gap_down` (directional, tone down): sign-aligned, so `sign = −1` → `−(return − ordinary return)`.

Directional cards are sign-aligned to their tone; magnitude cards use absolute returns. All returns gross of costs.

## Statistic (same as B-186 — per-symbol t-test, NOT market-adjusted / date-clustered)

Per detector and horizon:

1. Per-symbol mean forward excess over h sessions.
2. One-sample t-test across symbols at h = 20 (the decision statistic).
3. Thirds check: sign held in ≥ 2 of 3 time-thirds (B-186's spec §3 kept here; B-186b dropped it, but B-186c follows B-186's original labeling).
4. Holm across the family {squeeze, gap_down} at α = 0.05.
5. Floors: ≥ 30 names and ≥ 100 events, else TOO_FEW.

This deliberately reuses B-186's per-symbol statistic (not B-186b's market-adjusted + date-clustered one) because the question is **generalization to a disjoint panel**, not a different estimator.

## Labeling (same rule as B-186)

Both detectors form one family; Holm-corrected at α 0.05 across the two detectors (decision p = per-symbol p at 20d).

| Label | Rule |
|-------|------|
| `EDGE` | ≥ 30 names and ≥ 100 events; Holm p < 0.05; mean > 0; sign held in ≥ 2/3 thirds |
| `INVERTED` | the same, but mean < 0 |
| `ORDINARY` | floors met, nothing significant |
| `TOO_FEW` | floors not met |

## Run

```
py -3.14 -X utf8 tools/b186c_third_panel.py
```

Output: `CACHE_ROOT/b186c_third_panel.json`, plus a console table: detector, label, n_events, n_symbols, mean20, p20, p20_holm, thirds.

The result goes on `[[analyses/B-186c-Third-Panel-Squeeze-GapDown-Result]]`.

## Priors (recorded before the run)

- **squeeze's −0.79 pts / Holm p 0.0008 on the fresh panel may or may not reproduce** on the disjoint third panel — it is an exploratory, fresh-panel-only lead.
- **gap_down's +1.54% outperformance on the fresh panel may or may not reproduce** — same caveat.
- **"Shown as ordinary until then"** — neither lead is promoted pending the third-panel test. If a lead comes out ORDINARY on the third panel, it does not generalize and stays ordinary.

## Gate context

- **Supersedes:** nothing — B-186c has no prior pre-registration page; it is filed in Open-Backlog.md as a MEASURABLE-NOW item (line 189).
- **Linked from:** [[analyses/Open-Backlog]] (B-186c row), [[analyses/Chart-Tour-Base-Rates-Result]] (leads section), [[tools/b186c_third_panel]] (the run script).
- **User's verbatim instruction:** "next" — continuing the B-186 series after B-186b was completed; B-186c is the next un-run follow-up in the backlog's MEASURABLE NOW tier.

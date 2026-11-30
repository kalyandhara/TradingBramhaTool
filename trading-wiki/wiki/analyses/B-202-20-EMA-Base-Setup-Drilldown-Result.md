---
title: "B-202 — 20 EMA Base Setup Drill-Down: Result"
category: analysis
tags: [b-202, recommendation-audit, scanner-drilldown, ema-base-setup, underperformance, score-band, review-weight-down]
created: 2026-11-30
updated: 2026-11-30
sources: 2
related: [analyses/B-202-20-EMA-Base-Setup-Drilldown, reports/audit/2026-11.md, reports/audit/2026-10.md, tools/scanner_templates.py, tools/b202_ema_base_drilldown.py]
---

# B-202 — 20 EMA Base Setup Drill-Down: Result

**Run:** 2026-11-30, Python 3.14. Source: `portfolio_db.scanner_run_cache`, 1,889 stored hits (run_date 2026-09-24 → 2026-11-27), 1,889 at/above the firing floor (≥40), 446 unique symbols with bars, 205 mature hits with 21-session forward excess vs NIFTY 500 (^CRSLDX).
**Pre-registration:** [[analyses/B-202-20-EMA-Base-Setup-Drilldown]] — method fixed before the run.
**Output:** `CACHE_ROOT/b202_ema_base_drilldown.json`.

## Headline

| Metric | Value |
|--------|-------|
| n (mature hits) | 205 |
| Median 21d excess vs NIFTY 500 | **−6.32%** |
| Mean 21d excess | −7.09% |
| t-test vs 0 (p) | **1.4e-15** |
| Hit rate (excess > 0) | 28.3% |

This **confirms** both audits' "review weight down" proposal: October (n=205, −6.10%, t=−2.87) and November (n=42, −12.35%, t=−3.82). The drill-down uses the same convention (entry = next session's open, 21-session forward, excess vs NIFTY 500) and reproduces the aggregate almost exactly (−6.32% vs −6.10% / −12.35%).

## Score bands

| Band | n | Median excess | Mean excess | p | Hit rate |
|------|---|---------------|-------------|---|----------|
| <60 | 171 | −5.49% | −6.79% | 1.8e-12 | 29.2% |
| 60–74 | 34 | −7.62% | −8.58% | 2.1e-4 | 23.5% |
| 75–89 | 0 | — | — | — | — |
| 90+ | 0 | — | — | — | — |

**Prior falsified:** I expected a high-score band (≥75) might work even if the aggregate loses. **Zero hits** scored ≥75. The scanner's firing threshold of ≥40 admits almost exclusively low-quality setups, and even the best band (60–74) is deeply negative at p=2.1e-4. No score band clears positive significant excess.

## Sub-components (strong ≥14 vs weak <14)

| Component | Slice | n | Median excess | p |
|-----------|-------|---|---------------|---|
| Candle quality | strong | 150 | −5.27% | 5.5e-10 |
| Candle quality | weak | 55 | −7.75% | 3.3e-8 |
| Volume dry-up | strong | 100 | −8.14% | 1.1e-12 |
| Volume dry-up | weak | 105 | −3.11% | 4.9e-5 |
| Range compression | strong | 40 | −4.28% | 7.1e-4 |
| Range compression | weak | 165 | −6.77% | 5.9e-13 |
| Higher lows | strong | 55 | −4.12% | 3.8e-4 |
| Higher lows | weak | 150 | −6.91% | 9.0e-13 |
| Breakout volume | strong | 26 | −7.96% | 2.0e-4 |
| Breakout volume | weak | 179 | −5.49% | 1.4e-12 |

**Every sub-score split is significantly negative.** Two surprises:
- **Volume dry-up "strong" (−8.14%) is worse than weak (−3.11%)** — the very feature the scanner credits as bullish actually correlates with *worse* outcomes.
- Higher lows "strong" (−4.12%) is less bad than weak (−6.91%) but still deeply negative (p=3.8e-4).

No sub-score slice clears positive excess.

## Tags

| Tag slice | n | Median excess | p |
|-----------|---|---------------|---|
| Breakout confirmed | 26 | −7.96% | 2.0e-4 |
| Near breakout | 63 | −3.09% | 2.7e-3 |
| Neither | 116 | −7.40% | 9.3e-11 |

"Near breakout" is the least bad slice but still significantly negative (p=0.0027). Confirmed breakouts (−7.96%) underperform — the breakout-volume signal does not select better entries.

## Stop geometry

**Not computable.** The stored cards' `entry`/`stop` fields are 0/null in `scanner_run_cache` (the cache persists the card dict but these fields were 0 at save time), so stop distance vs ATR could not be calculated. This is a data-quality gap, not a finding.

## Decision

Per the pre-registered rule: **no score band ≥75 clears positive significant excess** (in fact no ≥75 hits exist at all), and every sub-score / tag slice is significantly negative. The audit's "review weight down" stands decisively.

**Recommendation:** down-weight or retire the 20 EMA Base Setup scanner. The ≥40 firing threshold admits almost exclusively losing setups; no slice (score band, sub-component strength, tag) is worth keeping. If the scanner is retained, it should fire only at a much higher bar — but with zero hits ≥75, even that cannot be validated on stored data.

## Priors check

| Prior | Outcome |
|-------|---------|
| Scanner not uniformly bad; a high-score band may work | **Falsified** — zero hits ≥75; every band negative |
| ≥40 firing threshold too permissive | **Confirmed** — almost all hits are low-score losers |
| "Breakout confirmed" outperforms "near breakout" | **Falsified** — breakout confirmed (−7.96%) worse than near breakout (−3.09%) |

## Output artifact

`CACHE_ROOT/b202_ema_base_drilldown.json` — full payload (headline, score bands, sub-scores, n_stored, n_at_floor, n_mature).

## Related

- [[analyses/B-202-20-EMA-Base-Setup-Drilldown]] — pre-registration (method fixed before this run)
- [[reports/audit/2026-11.md]] — November recommendation audit (proposed "review weight down")
- [[reports/audit/2026-10.md]] — October recommendation audit (proposed "review weight down")
- [[tools/b202_ema_base_drilldown]] — the script that produced this result

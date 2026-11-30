---
title: "B-186b — Market-Adjusted Re-Test of Gap-Up and AB=CD: Result"
category: analysis
tags: [b-186b, chart-tour, base-rate, market-adjusted, date-clustered, circuit-locked, earnings-control, gap-up, abcd, edge, ordinary]
created: 2026-11-30
updated: 2026-11-30
sources: 1
related: [analyses/B-186b-Market-Adjusted-Gap-ABCD, analyses/Chart-Tour-Base-Rates-Result, analyses/Chart-Tour-Base-Rates-Pre-Registration, analyses/Open-Backlog, tools/b186b_market_adjusted]
---

# B-186b — Market-Adjusted Re-Test: Result

**Run:** 2026-11-30, Python 3.14 (pandas 3.0.2, yfinance 1.4.1), panel `nifty500[:300]`, last 750 daily bars via `crt_sweep_overlap._fetch` (`{symbol}.NS`), NIFTY (`^NSEI`) live download.
**Pre-registration:** [[analyses/B-186b-Market-Adjusted-Gap-ABCD]] — method fixed before the run; no real-data run existed when the pre-registration was written.

## Headline

| Detector | Label | n_events | n_symbols | n_dates | mean20 (mkt-adj) | dc_t | dc_p | dc_p_holm | per-symbol p | circuit dropped |
|----------|-------|----------|-----------|---------|------------------|------|------|-----------|--------------|-----------------|
| gap_up   | **EDGE** | 1,950 | 252 | 444 | **+1.19%** | +2.363 | 0.0186 | **0.0371** | 4.6e-11 | 43 |
| abcd     | **ORDINARY** | 2,230 | 257 | 509 | **+0.47%** | +1.661 | 0.0974 | 0.0974 | 0.0071 | — |

**Method (from pre-registration):** market-adjusted excess = stock forward log return − NIFTY forward log return over h ∈ {5, 20, 60}; date-clustered t-test at the 20-session horizon is the decision statistic (one obs per event date); Holm α=0.05 across the two detectors; circuit-locked exclusion + earnings control for gap_up; floors ≥30 names / ≥100 events.

## What changed vs B-186

| Threat (B-186 review I-2) | B-186b fix | Effect seen |
|---------------------------|------------|-------------|
| Clustered events inflate p | date-clustered SEs (decide at date level) | gap_up p: per-symbol 4.6e-11 → date-clustered 0.0186; abcd p: 0.0071 → 0.0974 |
| Upper circuits | exclude locked bars (close≥high·0.9999, tiny range, gap≥3%) | 43 gap_up events dropped (~2.2%) |
| Post-earnings drift | ±3-session earnings-matched control | not-near gap-ups +2.88% vs near-earnings +0.65% |
| Regime drift (own-mean subtraction) | subtract NIFTY return instead | gap_up mean20: +2.89% → +1.19%; abcd: +1.18% → +0.47% |

Both detectors still clear the floors (≥30 names, ≥100 events), so TOO_FEW never applied. Holm is applied across the family {gap_up, abcd}.

## Detector-level reading

### gap_up → EDGE (barely)

Mean20 = +1.19% market-adjusted; date-clustered p = 0.0186, Holm p = 0.0371 < 0.05. The edge **survives** market adjustment and date clustering, but it is much weaker than B-186's +2.89% / 2.5e-13 suggested.

- **Clustering matters enormously:** per-symbol p = 4.6e-11 vs date-clustered p = 0.0186. Index-wide gap days move dozens of names together; the date level has only 444 independent dates, and Holm over two detectors pushes p to 0.037 — significant, but not remotely at the 1e-13 level B-186 claimed.
- **Circuit-locked exclusion bites:** 43 event bars (~2.2%) look locked at the upper band and are dropped. The edge is not purely an uninvestable upper-circuit artifact, but a modest share is mechanical continuation.
- **Not just earnings drift:** gap-ups *not* near earnings (+2.88%, n=1,255) dominate gap-ups within ±3 sessions of earnings (+0.65%, n=210). So the gap phenomenon is genuine, though earnings-adjacent gap-ups are weaker than B-186's aggregate suggested.

Per-horizon mean20 (market-adj): h=5 and h=60 reported in the JSON output at `CACHE_ROOT/b186b_market_adjusted.json`; the decision was taken at h=20 only.

### abcd → ORDINARY

Mean20 = +0.47% market-adjusted; date-clustered p = 0.0974 (Holm p = 0.0974, not significant at α=0.05). B-186's +1.18% / p=0.017 per-symbol does not survive date clustering: at the date level (509 dates) the edge is indistinguishable from zero. The per-symbol t-test was optimistic, exactly as review I-2 warned.

## Priors check (recorded before the run)

| Prior | Outcome |
|-------|---------|
| gap_up's 2.5e-13 per-symbol p expected to collapse under date clustering | **Confirmed** — to 0.0186 |
| abcd's +1.18% may survive market adjustment | **Not confirmed** — +0.47%, p=0.0974, ORDINARY |
| Circuit-locked exclusion drops a non-trivial share | **Partially** — 43 of 1,950 (~2.2%) |
| Earnings control: near-earnings gap-ups dominate | **Reversed** — not-near (+2.88%) dominates near-earnings (+0.65%) |

## Conclusion

- **gap_up** remains an EDGE at α=0.05 after Holm (p_holm = 0.0371), but with a modest +1.19% mean20 — far weaker than B-186's +2.89%. It is a real, investable-ish gap phenomenon (not just earnings drift, not just upper circuits), but the significance is thin and the date-clustered df is only 443. Treat as a weak edge with low coverage.
- **abcd** is ORDINARY — no edge survives market adjustment + date clustering. Do not treat AB=CD as having base-rate support on this panel.

Per the pre-registration's confirmatory-panel rule: **no EDGE was confirmed strongly enough to trigger a mandatory confirm run** — gap_up's Holm p (0.0371) clears the bar but with a thin margin; abcd is ORDINARY. A confirmatory re-run on `nifty500[300:500]` is optional and not required by the pre-registration.

## Output artifact

`CACHE_ROOT/b186b_market_adjusted.json` — full payload (per-detector aggregates, per-horizon means, earnings split, Holm-adjusted p-values, method string).

## Related

- [[analyses/B-186b-Market-Adjusted-Gap-ABCD]] — pre-registration (method fixed before this run)
- [[analyses/Chart-Tour-Base-Rates-Result]] — B-186 original result being re-tested
- [[tools/b186b_market_adjusted]] — the script that produced this result

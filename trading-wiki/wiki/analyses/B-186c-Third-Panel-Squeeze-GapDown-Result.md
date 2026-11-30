---
title: "B-186c — Third-Panel Test of Squeeze and Gap-Down Leads: Result"
category: analysis
tags: [b-186c, chart-tour, base-rate, third-panel, squeeze, gap-down, inverted, ordinary]
created: 2026-11-30
updated: 2026-11-30
sources: 1
related: [analyses/B-186c-Third-Panel-Squeeze-GapDown, analyses/Chart-Tour-Base-Rates-Result, analyses/Open-Backlog, tools/b186c_third_panel]
---

# B-186c — Third-Panel Test: Result

**Run:** 2026-11-30, Python 3.14 (pandas 3.0.2), third panel = `niftytotalmarket \\ nifty500` = 251 names, last 750 daily bars via `crt_sweep_overlap._fetch` (`{symbol}.NS`).
**Pre-registration:** [[analyses/B-186c-Third-Panel-Squeeze-GapDown]] — method fixed before the run; no real-data run existed when it was written.
**Output:** `CACHE_ROOT/b186c_third_panel.json`.

## Headline

| Detector | Label | n_events | n_symbols | mean20 | p20 | Holm p | thirds | vs fresh-panel lead |
|----------|-------|----------|-----------|--------|-----|--------|--------|---------------------|
| squeeze  | **INVERTED** | 1,102 | 188 | **−0.84%** | 8.2e-5 | **1.6e-4** | [−1, −1, −1] | **Reproduces** |
| gap_down | **ORDINARY** | 148 | 148 | −1.52% | 0.159 | 0.159 | [−1, −1, +1] | **Does not reproduce** |

**Method (same as B-186, not B-186b):** per-symbol mean forward excess minus the stock's own ordinary forward return over h ∈ {5, 20, 60}; per-symbol t-test at h=20 (decision statistic); thirds check; Holm across the family {squeeze, gap_down} at α=0.05; floors ≥30 names / ≥100 events. This is B-186's original statistic — the question is generalization to a disjoint panel, not a different estimator.

## Per-lead reading

### squeeze → smaller moves: REPRODUCED as INVERTED

On the fresh panel `nifty500[300:500]`, moves after a squeeze were −0.79 pts @20d (Holm p 0.0008). On this disjoint third panel: **−0.84% @20d, Holm p 1.6e-4, sign held in all 3 thirds**.

The lead generalizes: after a Bollinger squeeze, the next 20 sessions move *less* than the stock's ordinary move (mean −0.84% vs |return| baseline). This matches B-101 ("a coil precedes an ordinary move") and runs against eVector's "a large move often follows". The effect is consistent (all three thirds negative) and Holm-significant across the two-detector family.

### gap_down → bounce: does NOT reproduce

On the fresh panel, unfilled gap-downs outperformed by +1.54% over 20d (main panel −0.77%, p 0.04). On this disjoint third panel: **−1.52% mean20 but Holm p = 0.159** — not significant, and the thirds are sign-unstable [−1, −1, +1]. Floors are met (148 names, 148 events) so it is ORDINARY, not TOO_FEW.

The gap-down bounce is a fresh-panel artefact; it does not generalize to names outside NIFTY 500.

## Conclusion

| Lead | Fresh panel | Third panel (B-186c) | Verdict |
|------|-------------|----------------------|---------|
| squeeze → smaller moves | INVERTED −0.79 pts, Holm p 0.0008 | INVERTED −0.84%, Holm p 1.6e-4 | **Reproduces** — promote from lead to measured finding |
| gap_down → bounce | INVERTED +1.54% @20d | ORDINARY −1.52%, Holm p 0.159 | **Does not generalize** — stays ordinary |

Per the pre-registration's labeling rule: squeeze is now INVERTED on a panel disjoint from both B-186 panels, so it can be shown as more than ordinary; gap_down remains ORDINARY ("shown as ordinary until then" — and then it was, and still is).

Note on method: B-186b (market-adjusted, date-clustered) already showed gap_up's per-symbol significance collapses under clustering. B-186c deliberately uses B-186's original per-symbol statistic on a disjoint panel — so these numbers are directly comparable to B-186's fresh-panel leads, not to B-186b's clustered statistic.

## Output artifact

`CACHE_ROOT/b186c_third_panel.json` — full payload (asOf, panel description, n_symbols_total, labelled detector rows with mean5/20/60, p20, p20_holm, thirds, n_events, n_symbols).

## Related

- [[analyses/B-186c-Third-Panel-Squeeze-GapDown]] — pre-registration (method fixed before this run)
- [[analyses/Chart-Tour-Base-Rates-Result]] — B-186 result containing the two fresh-panel leads
- [[tools/b186c_third_panel]] — the script that produced this result

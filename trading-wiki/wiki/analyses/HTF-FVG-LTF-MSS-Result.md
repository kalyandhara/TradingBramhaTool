---
title: "HTF FVG + LTF MSS Entry (upg) — Result"
category: analysis
tags: [result, fair-value-gap, market-structure, multi-timeframe, entry-model, ict]
timeframe: swing
created: 2026-12-11
updated: 2026-12-11
sources: 0
related: [analyses/HTF-FVG-LTF-MSS-Pre-Registration, concepts/Fair-Value-Gap, concepts/Market-Structure-CHOCH-BOS]
---

# Analysis: HTF FVG + LTF MSS Entry (bead upg) — 2026-12-11

**Registered label: INVERTED.** The registered T−B1 contrast is contaminated by a flaw in
the pre-registered matching rule (explained below), so we don't rely on it. The clean
evidence points the same way: the 1h structure shift inside a daily gap is **worse** than
a gap tap with no shift, and loses money net of costs. **Nothing gets built.**

Run with `tools/htf_fvg_ltf_mss_study.py` (6 unit tests), following
[[analyses/HTF-FVG-LTF-MSS-Pre-Registration]] (commit d12cc35). Output is in
`htf_fvg_ltf_mss_study.json` under the cache root.

## Thesis

A shift inside a higher-timeframe gap beats the same shift elsewhere (B1), and beats a
gap tap that gets no shift (B2). See the pre-registration.

## Panel

- `nifty500[300:500]`, with 1h bars covering 2023-08 to 2026-12-11, fetched once on
  2026-12-11.
- 193 of 200 names fetched. Seven recent listings returned empty frames (NTPCGREEN,
  OLAELEC, PREMIERENE, SAGILITY, SWIGGY, TBOTEK, WAAREEENER).
- **171 names were used.** The rest were dropped for having fewer than 300 sessions or
  no daily data.
- **Events:** 4,286 T; 15,025 B2; 3,889 matched B1 pairs, drawn from a pool of 38,680.
  All floors were met.

## Evidence (net of 0.10%, symbol as the unit, n = 171)

| Horizon | T own | T − B2 (clean) | T − B1 (contaminated) |
|---|---|---|---|
| 1 session | −0.18%, p 0.0001 | −0.11pp, p 0.037 | −0.39pp |
| **5 sessions (deciding)** | **−0.48%, p 1e-7** | **−0.48pp, p 9e-6** | −1.44pp, p 5e-24 |
| 10 sessions | −0.44%, p 0.0004 | −0.50pp, p 0.001 | −2.34pp |

- **B2 on its own** (tap with no shift) at 5 sessions: +0.01%, p 0.86. The tap by itself
  is ordinary.
- **Plan R for T** (stop at the move's extreme minus 0.1 ATR, 2R target, 10-session time
  stop): −0.075R, p 0.0003.
- **By direction:**
  - bull T−B2: −0.37pp, p 0.052;
  - bear T−B2: −0.44pp, p 0.005.

  Both are negative.
- **Chronological thirds, T−B2:** −0.27, −1.03 and −0.13pp. All three are negative.

## Why T−B1 cannot be used: matching flaw in the pre-registration

The matching rule picked the **nearest** B1 event in the same quarter, on either side of
the T event. A T event can only happen once price has travelled into a gap, so a B1
picked *before* a T event is chosen partly by the move that follows it. That is
selection on the future price path. Check on the first 60 panel names:

| B1 group | Mean 5-session return | Events |
|---|---|---|
| All structure shifts outside any gap | −0.02% | 12,404 |
| Matched B1 that fired **before** its T | **+1.52%** | 716 |
| Matched B1 that fired **after** its T | +0.20% | 543 |

The matched B1 arm earned +0.99% (p 1e-17) only because of this selection. On their own,
structure shifts are ordinary: about +0.26% long and −0.23% short, against −0.07% and
−0.13% for a random entry (spot check on 8 names). The registered label **INVERTED** is
the rule's own output and is recorded as such. The magnitude of T−B1 means nothing.

**Lesson for future designs:** match controls only on information known at the test
event's time, for example the nearest B1 *after* the T event, or calendar-matched random
bars. Never use "nearest in either direction" when the test event is defined by a price
path.

## Side reads (not deciding)

- **S2, gap size** (T mean at 5 sessions): small −0.26%, mid −0.31%, large −0.82%.
  Bigger gaps are worse.
- **S2, gap age at tap:** 1–5 sessions −0.50%, 6–20 sessions −0.32%, 21+ sessions −0.07%.
  Fresh gaps are worse.
- **S3, against a placebo gap of the same width** shifted away from the real one: T −
  placebo = −0.19pp, p 0.10 (3,078 placebo events). The real gap does no better than a
  fake one.
- **S1, 15m on 5 names:** 54 T events, mean +0.67%. Too few to read anything into.

## Conclusion

The nesting adds nothing, and if anything it takes away. A 1h break *in the gap's
direction* right after a daily gap tap tends to fail. That fits the desk's earlier
findings that CHOCH/BOS-style confirmation selects nothing (B-58, B-167). This is the
fourth smart-money-concept "confirmation" measured on this desk, and the fourth that does
not work.

## Action Taken / Plan

- Bead Trading_Bramha-upg is closed. A `named_studies.py` entry was added (verdict
  NEGATIVE).
- No label, scanner or vote. The FVG, CHOCH and OTE scanners are unchanged. Entry
  models 1–4 stay unbuilt.
- Not pre-registered, so not claimed: the clean −0.48pp could be read as a fade signal
  ("shift into a fresh daily gap fails"). Testing it would need its own pre-registration
  on a fresh panel.

## Related Pages

- [[analyses/HTF-FVG-LTF-MSS-Pre-Registration]]
- [[concepts/Fair-Value-Gap]]
- [[concepts/Market-Structure-CHOCH-BOS]]
- [[analyses/Open-Backlog]]: B-58, B-167

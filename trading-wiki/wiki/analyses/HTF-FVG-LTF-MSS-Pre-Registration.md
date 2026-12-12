---
title: "HTF FVG + LTF MSS Entry (upg) — Test Design (pre-registered)"
category: analysis
tags: [pre-registration, fair-value-gap, market-structure, multi-timeframe, entry-model, ict]
created: 2026-12-11
updated: 2026-12-11
sources: 0
related: [concepts/Fair-Value-Gap, concepts/Market-Structure-CHOCH-BOS, analyses/Open-Backlog]
---

# HTF FVG + LTF MSS Entry (bead Trading_Bramha-upg) — Test Design (pre-registered)

**Written before the run. When this page was committed, `tools/htf_fvg_ltf_mss_study.py`
did not exist, no 1h panel had been fetched for this purpose, and no result had been computed.**

## Thesis

This is the fifth of the "5 more entry models" from an outside social-media card. A daily
(HTF) fair value gap is tapped, then a lower-timeframe (LTF) market structure shift fires
inside the gap, in the gap's direction. Followers of the method say the shift inside the
gap is what turns a zone into an entry.

The desk has already measured the parts on their own, and none of them carries an edge:

- **FVG:** gaps are not magnets. Any Touch is +2.1pp over a placebo of the same width
  ([[concepts/Fair-Value-Gap]]).
- **CHOCH/MSS:** B-58, −0.64%, p_rot 0.120, over 5,048 events.
- **CISD/BOS confirmation after a sweep:** B-167, −0.02pp, p 0.97.

The only new claim here is the **nesting**: a shift *inside* an HTF gap beats the same
shift anywhere else, and beats a gap tap that has no shift. **Prior: NOT ESTABLISHED.**
We expect a null.

## Data (decided now, and why)

- **15m is too thin.** `intraday.db` holds 15m bars for **6 symbols over 144 sessions**
  (checked 2026-12-11). Yahoo serves only 60 days of 15m bars, so that history cannot be
  backfilled. 15m data is used for a **side read only** (S1 below) and decides nothing.
- **The LTF is 1h.** Yahoo serves 730 days of 1h bars for any symbol.
- **Panel:** `nifty500[300:500]`, 200 names. It was chosen because no intraday study has
  used it. Each name gets one fetch of `period=730d, interval=1h` into `intraday.db`,
  after which the panel is frozen. Names with fewer than 300 sessions of 1h bars are
  dropped, and the dropped list is reported.
- **HTF:** daily bars from the desk's usual daily source, over the same span, plus 250 bars
  of earlier history so that gaps formed before the span can be found.
- **Time zones:** every timestamp is converted to IST before any join. A 1h bar belongs to
  the NSE session date of its IST timestamp. Local machine time (US Eastern) is never used.

## Definitions (fixed)

**HTF gap.** The three-candle gap from `tools/fvg.js` `findZones`, applied to daily bars,
with `minSizePct = 0.25`:
- **bullish:** day *i*'s low is above day *i−2*'s high;
- **bearish:** the mirror image.

A gap becomes **live** on the session after day *i*. It **dies** at the first daily
close beyond its far edge (below the bottom for a bullish gap, above the top for a
bearish one), or after 120 sessions, whichever comes first. A gap can arm only once, on
its first tap.

**Tap.** The first 1h bar, while the gap is live, whose range overlaps [bottom, top].

**LTF MSS (bullish; bearish is the mirror).** The tap opens a watch. During the watch, an
MSS is the first 1h close above the latest confirmed 1h swing high, using `bos_bar`
semantics from `tools/sweep_confirm_study.py` with pivot p = 3. A pivot at bar q counts
only once it is confirmed at q + p, so the rule does not look ahead. The watch lasts at
most **14 1h bars** (about 2 sessions) after the tap. Two conditions must hold:
- the swing high being broken formed at or before the tap;
- no 1h bar between the tap and the MSS closes below the gap bottom.

If the gap dies first, the watch is cancelled.

**Entry.** The open of the 1h bar after the MSS bar.

**Plan (secondary).**
- Stop: the lowest low from the tap to the MSS, minus 0.1 × ATR14 on 1h bars.
- Target: 2R.
- Time stop: 10 sessions.
- Costs: 0.10% round trip.

## Arms

| Arm | Event |
|---|---|
| **T (test)** | HTF gap tap followed by an LTF MSS in the gap's direction, as defined above |
| **B1 (shift elsewhere)** | Same MSS rule on the same symbols and span, **not** inside any live HTF gap. Each T event is matched 1:1, without replacement, to the nearest non-overlapping B1 event of the same symbol and direction in the same calendar quarter |
| **B2 (tap, no shift)** | HTF gap taps whose watch expires with no MSS. The "entry" is the open of the 1h bar after the watch ends |

## Outcome and statistics (fixed)

- **Primary outcome:** the log return from entry to the close of the **5th** NSE session
  after entry, in the trade's direction, net of 0.10%.
- **Secondary outcomes:**
  - the same return at 1 and 10 sessions;
  - plan R (stop / 2R / time stop).
- **Unit:** the symbol. For each symbol, compute the mean of T − B1 (and of T − B2), then
  run a one-sample t-test across symbols. Bullish and bearish events are pooled; each
  direction is also reported on its own, but the split decides nothing.
- **Floors:** at least 40 symbols with T events, at least 150 T events, and at least 100
  matched B1 pairs.

## Decision rule (fixed now)

The two deciding contrasts are T − B1 and T − B2, at the 5-session horizon, with a Holm
correction over the two (α 0.05).

- **NESTING EDGE**, which needs all of the following:
  - both contrasts are > 0 and pass Holm;
  - at least 2 of 3 chronological thirds are positive for each contrast;
  - T's own net mean is > 0;
  - the floors are met.
- **INVERTED:** both contrasts are < 0 and pass Holm.
- **TOO FEW:** a floor is missed.
- **NULL:** anything else. This includes the case where only one contrast passes.

## Side reads (reported, never deciding)

- **S1:** the same rules on 15m bars for the 6 names in `intraday.db`, using a 56-bar
  watch. Only counts and the mean are reported, with no p.
- **S2:** results split by gap size tercile and by the gap's age at tap (1–5, 6–20, and
  21+ sessions).
- **S3:** T against a placebo gap of the same width, shifted by its own height away from
  the real gap, with the same tap and MSS rules. This checks whether the gap itself does
  any work.

## Pre-registered actions

1. **NESTING EDGE:**
   - add an `HTF FVG + LTF MSS` **label** to the chart tour, with the measured base rate;
   - pre-register a confirmation run on `nifty500[:300]` before any scanner or vote.
2. **NULL, INVERTED or TOO FEW:**
   - close bead upg with the numbers;
   - add a `named_studies.py` entry and a short section in [[concepts/Fair-Value-Gap]];
   - build nothing.
3. **Either way, nothing changes:** no change to the existing FVG, CHOCH or OTE scanners,
   and no change to the sweep cards. Entry models 1–4 stay unbuilt, as decided on
   2026-12-11.

## Related Pages

- [[concepts/Fair-Value-Gap]]
- [[concepts/Market-Structure-CHOCH-BOS]]
- [[analyses/Open-Backlog]]: B-58, B-167; bead Trading_Bramha-upg

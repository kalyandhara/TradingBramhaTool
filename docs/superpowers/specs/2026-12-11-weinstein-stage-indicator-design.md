# Weekly Weinstein Stage Indicator — Design (bead Trading_Bramha-90g)

**Status:** approved in brainstorming 2026-12-11 (session bead Trading_Bramha-80a).
**Kind:** chart display and context only. Stage analysis is **unmeasured** on this desk,
so this adds no scanner, vote or alert.

## Goal

Add a Weinstein stage indicator to the Chart Tool's `1w` timeframe, like the
TradingView "Stage Analysis" script the user shared. It draws:

- the 30-week SMA;
- stage-coloured bands;
- labels at each stage change;
- a stage box;
- a summary panel with weeks in stage, slope, distance from the SMA, Mansfield RS and
  relative volume.

## Decisions (from brainstorming)

| Question | Decision |
|---|---|
| Surface | Chart overlay + summary panel only |
| Timeframe | **`1w` only**; disabled on every other timeframe |
| Telling Stage 1 from Stage 3 | **By prior stage**: state carries forward week to week |
| Build | Own pure JS module `tools/stage_analysis.js` (like `fvg.js`), no server change |
| Thresholds | Named defaults, editable in settings, not fitted to anything |

## Existing pieces (left unchanged)

- `scan_stage2_uptrend` (`tools/scanner_templates.py:152`): daily Minervini stack. B-35
  showed it is one detector with Momentum Continuation, so a second Stage 2 scanner adds
  nothing.
- `stock_council._infer_stage` (`tools/stock_council.py:352`): a daily 50/200 heuristic.
- Chart **RS vs Benchmark** (`chart_dashboard.html`, key `rs`): already fetches and
  timestamp-aligns `^NSEI`. Mansfield RS reuses that aligned series and its join.

## Unit 1 — `tools/stage_analysis.js`

Pure computation with no DOM access. It uses the same IIFE/global export pattern as
`fvg.js`, so both the browser and node can load it.

```
StageAnalysis.compute(bars, bench, opts) -> {
  sma[],        // 30-wk SMA per bar (null in warm-up)
  slopePct[],   // % change of sma over slopeLen bars
  stage[],      // 1|2|3|4 confirmed stage per bar, null in warm-up
  changes[],    // {idx, from, to, label}; label "Stage N" or "Stage 2 · volume breakout"
  boxes[],      // {stage, startIdx, endIdx, high, low} for each Stage 1 / Stage 3 run
  rs[],         // Mansfield RS per bar, null if no bench or warm-up
  volRatio[],   // volume / avg(volume, volLen)
  summary       // last-bar readout (below)
}
```

`bars` holds `{time, open, high, low, close, volume}`, ascending. `bench` holds
`{time, close}` already aligned to `bars` (same length, `close` may be null), or `null`.

### Defaults (`opts`)

| Name | Default | Meaning |
|---|---|---|
| `maLen` | 30 | SMA length, weeks |
| `slopeLen` | 4 | slope lookback, weeks |
| `flatPct` | 0.75 | slope within ±0.75 % counts as flat |
| `confirm` | 2 | consecutive weeks a raw stage must hold to become the stage |
| `volLen` | 10 | volume average length, weeks |
| `volMult` | 1.5 | breakout volume multiple |
| `rsLen` | 52 | Mansfield RS SMA length, weeks |

### Rules (per bar i, after warm-up)

1. **SMA and slope.** `sma[i]` = SMA(close, maLen).
   `slopePct[i] = (sma[i] / sma[i − slopeLen] − 1) × 100`.
   - **rising** if `slopePct > flatPct`;
   - **falling** if `slopePct < −flatPct`;
   - **flat** otherwise.
2. **Raw stage**, from the previous *confirmed* stage `prev`:
   - close > sma and rising → **2**
   - close < sma and falling → **4**
   - otherwise, if `prev` is 2 or 3 → **3**; if `prev` is 4 or 1 → **1**
   - otherwise, if `prev` is null (first stage after warm-up): **1** if close ≤ sma,
     **3** if close > sma. This guess is flagged `undetermined: true`. It gets **no change
     marker**, its band is drawn faded, and the panel says "undetermined base" until the
     first real confirmed change. If the first raw stage is 2 or 4 it is used directly
     and is not flagged.
3. **Confirmation.** The confirmed stage changes to raw stage `r` only after `r` has held
   for `confirm` consecutive bars. The change is recorded at the bar where confirmation
   completes. Until then the previous stage carries on, so every change is labelled
   `confirm − 1` bars late. The panel states this lag.
   **Only completed weeks count.** A week is complete when its last trading day is before
   today **in IST** (never the machine's local date, which is US Eastern). The
   in-progress week gets a provisional raw stage, shown in the panel as "This week (in
   progress): Stage X?". It never confirms a change, creates a marker or extends a box.
4. **Stage box.** For each run of confirmed Stage 1 or 3, the box is the max high and min
   low over the run's bars. It is updated live while the run continues.
5. **Change label.** A 1→2 change is labelled **"Stage 2 · volume breakout"** when the
   confirming bar closes above the preceding Stage 1 box high and
   `volume ≥ volMult × avg(volume, volLen)` on that bar (the average excludes that bar).
   Every other change is labelled "Stage N". A direct 4→2 or 2→4 change (no base in
   between) is allowed and labelled "Stage 2 (no base)" / "Stage 4 (no base)". It can
   **never** carry the volume-breakout label, which needs a real Stage 1 box.
6. **Mansfield RS.** `ratio = close / bench.close`.
   `rs[i] = (ratio[i] / SMA(ratio, rsLen)[i] − 1) × 100`.
   It is null wherever `bench` is missing or the window has a null. Leading bars before
   the benchmark's first print are **null**: they don't borrow its first close the way
   the RS vs Benchmark line does.
7. **Volume ratio.** `volRatio[i] = volume[i] / avg(volume over i−volLen..i−1)`.

**Option clamping.** `compute()` clamps each option to a range and falls back to the
default when a value isn't a finite number:

| Option | Allowed range |
|---|---|
| maLen | 5–100 |
| slopeLen | 1–26 |
| flatPct | 0–10 |
| confirm | 1–8 |
| volLen | 2–52 |
| volMult | 1–10 |
| rsLen | 10–104 |

Bad options can never produce NaN stages.

**Warm-up:** `maLen + slopeLen` bars (34 by default). Before that, `stage` is null.
**No look-ahead:** every value at bar i uses only bars ≤ i.

### Summary (last bar)

The summary holds:
- `stage` and its name (Basing, Advancing, Topping or Declining) with a one-line meaning;
- `weeksInStage`;
- `slopePct` and `priceVsMaPct`;
- `box` (low–high, or "—" outside Stages 1/3);
- `rs` (or "—");
- `volRatio`.

## Unit 2 — chart wiring (`tools/chart_dashboard.html`)

- **Load the module:** `<script src="/stage_analysis.js"></script>` next to `fvg.js`.
  `chart_server.py` already serves `/<name>.js`.
- **Indicator entry:** "Stage Analysis (Weinstein)" in the Trend group. It is **enabled
  only when the timeframe is `1w`**. Elsewhere it is greyed out with the tooltip "Weekly
  only. Switch to 1W". If it is on and the user leaves `1w`, it is hidden; it comes back
  on returning.
- **Drawing:**
  - the SMA line, green while rising, red while falling, grey while flat;
  - background bands per confirmed stage, all low-opacity: 1 yellow, 2 green, 3 orange,
    4 red;
  - a series marker at each change, using the change label. All stage markers use the
    same muted style; the volume-breakout marker gets **no extra emphasis**. Each marker
    has a hover tooltip: "Stage change (unmeasured on this desk)";
  - the stage box as two dashed horizontal segments spanning the run.
- **Panel:** an `.stage-info` box pinned bottom-right that collapses on header click, like
  `.fvg-info`. It holds the summary rows and a footer: "Unmeasured on this desk: context,
  not a signal. Stage changes confirm after 2 weeks."
- **Benchmark:** extract `fetchBenchmarkAligned(pane, bars)` out of `fetchRsData`. Today
  `fetchRsData` returns early unless the RS sub-pane is open, and it fetches, aligns and
  draws in one function. The new helper:
  - fetches `^NSEI` for the pane's timeframe;
  - carries the last known close forward on missing bars;
  - caches the result per symbol and timeframe;
  - returns the series with a flag on leading bars that have no print yet.

  RS vs Benchmark keeps its current behaviour, including borrowing the first close for
  leading bars. The stage indicator uses null for those bars. If the fetch fails, RS
  shows "—" and everything else still draws.
- **Settings:** the seven `opts` are editable in the indicator's settings, using the
  existing per-indicator settings pattern.
- **Service worker:** `sw.js` already serves code network-first (see the PWA memory), so
  no cache change is needed. Verify through the path the user actually loads.

## Testing

`tools/test_stage_analysis.py` drives the module through node, like
`test_fvg_inversion.py`, and is skipped if node is missing. It uses synthetic series:

1. A rising series → Stage 2 after warm-up and confirmation.
2. 2 → flat → **3**; 4 → flat → **1** (Stages 1 and 3 decided by prior stage).
3. A one-week flicker does not change the stage when `confirm = 2`.
4. The box high and low equal the run's max high and min low.
5. A 1→2 change is labelled "volume breakout" at volume ≥ 1.5× average, and plain
   "Stage 2" below that, or when the close is inside the box.
6. Mansfield RS equals a hand-computed value; with `bench = null`, every `rs` is null.
7. Warm-up: `stage[i]` is null for i < 34.
8. A direct 4→2 change is labelled "(no base)" and never "volume breakout".
9. A first stage guessed as 1/3 is flagged undetermined and gets no marker; a first raw
   stage of 2 is not flagged.
10. A partial last week never confirms a change (`confirm = 1` with a partial week → no
    marker); completeness is decided against an IST date passed in by the test.
11. Bad options (0, negative, NaN, huge) are clamped, and no stage is NaN.
12. `fetchBenchmarkAligned` keeps RS vs Benchmark's output identical (checked in the
    browser before and after the change).
13. **No look-ahead:** for several k, `compute(bars[0..k])` matches the full run's
   `stage`, `changes` and `rs` up to k.

**Manual check:** open the Chart Tool on `1w` for one real stock in the in-app browser.
Confirm the bands, labels, box and panel draw; that the indicator is disabled on `1d`;
and that the console has no errors. Take a screenshot.

## Out of scope

- No daily or resampled view, no Python port, no desk or screener column.
- No scanner, vote, alert or score input.
- No change to `scan_stage2_uptrend`, `_infer_stage` or RS vs Benchmark.
- **Possible follow-up, not part of this bead:** pre-register "Stage 1→2 volume breakout
  vs an ordinary bar" before the label is ever treated as a signal.

## Stress Test Results: weekly Weinstein stage indicator

Bead Trading_Bramha-q0v, 2026-12-11.

### Resolved Decisions
- **In-progress week:** only completed weeks (judged by IST date) confirm stages. The
  current week is provisional and shown as such.
- **First stage after warm-up:** a guessed Stage 1/3 is flagged undetermined, with no
  marker and a faded band. A raw Stage 2/4 is used directly.
- **Direct jumps:** 4→2 and 2→4 are allowed and labelled "(no base)". The volume-breakout
  label needs a real Stage 1 box.
- **Benchmark:** a shared, cached `fetchBenchmarkAligned` replaces the RS-only path.
  Mansfield RS is null before NIFTY's first print. RS vs Benchmark is unchanged.
- **Settings and security:** options are clamped and tested. The panel holds only
  formatted numbers and fixed labels. No new security surface.
- **Risk of reading as a signal:** muted markers, an "unmeasured" tooltip on every
  marker, and a P3 bead to pre-register the breakout test.

### Changes Made
- Rules 2, 3, 5 and 6, plus option clamping, the benchmark wiring and the markers, were
  updated. Tests 8–12 were added.

### Deferred / Parking Lot
- Pre-registering "Stage 1→2 volume breakout vs an ordinary bar" (separate P3 bead).

### Confidence Assessment
- Overall: **High**. This is pure client-side compute with explicit rules and a
  look-ahead test.
- Area of concern: refactoring `fetchRsData` touches a working, previously debugged path
  (alignment bug B-1, measured 2026-08-05). Keep its output byte-identical.

# Weekly Weinstein Stage Indicator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use beads-superpowers:subagent-driven-development (recommended) or beads-superpowers:executing-plans to implement this plan task-by-task. Each Task becomes a bead (`bd create -t task --parent <epic-id>`). Steps within tasks use checkbox (`- [ ]`) syntax for human readability.

**Goal:** Add a display-only Weinstein stage indicator to the Chart Tool's `1w` timeframe. It
draws a 30-week SMA, stage bands, change markers and stage boxes, plus a card holding
weeks in stage, slope, distance from the SMA, Mansfield RS and relative volume.

**Architecture:**
- **`tools/stage_analysis.js`** is a pure computation module (IIFE exporting
  `window.StageAnalysis`, same shape as `fvg.js`). It is unit-tested through node from
  pytest.
- **`tools/chart_dashboard.html`** loads the module, registers the indicator, draws it
  only on `1w`, and gets NIFTY from a new shared, cached helper `fetchBenchmarkAligned`.
  That helper is extracted from `fetchRsData`, whose output must stay identical.

**Tech Stack:**
- vanilla JS;
- TradingView Lightweight Charts **v4.1.3** (`tools/lightweight_charts.js`), which allows
  per-point colours on line and histogram data;
- pytest with node (`subprocess`) for the JS tests;
- Flask `chart_server.py`, which serves only the modules referenced by `<script>` tags in
  the page (`_page_modules()`).

**Spec:** `docs/superpowers/specs/2026-12-11-weinstein-stage-indicator-design.md`, which
includes the Stress Test Results. Bead: Trading_Bramha-90g.

## Global Constraints

- **Display only:** no scanner, vote, alert or score input. Every surface says "unmeasured
  on this desk".
- **Timeframe:** drawn only when `pane.tf === '1w'`. Turning it on elsewhere shows a card
  saying "Weekly only. Switch to 1W" and draws nothing.
- **Defaults (verbatim):** maLen 30, slopeLen 4, flatPct 0.75, confirm 2, volLen 10,
  volMult 1.5, rsLen 52.
- **Option ranges (verbatim):** maLen 5–100, slopeLen 1–26, flatPct 0–10, confirm 1–8,
  volLen 2–52, volMult 1–10, rsLen 10–104. A non-finite value falls back to the default.
- **Warm-up:** `stage[i]` is null for i < maLen + slopeLen (34).
- **Completed weeks:** only completed weeks confirm stages. Completeness is judged against
  the **IST** date (`Asia/Kolkata`), never the machine's local date (US Eastern).
- **No look-ahead:** every value at bar i uses only bars ≤ i.
- **RS vs Benchmark:** its output must be **identical** before and after the refactor.
- **Panel text:** only `toFixed` numbers and fixed strings. No symbol or other feed text
  goes into `innerHTML`.
- **Two deviations from the spec,** both to be confirmed by the user at the plan gate:
  1. **No settings UI.** The chart has no per-indicator settings pattern (every indicator
     uses fixed parameters, e.g. "Ichimoku Cloud (9, 26, 52)"). `compute()` takes and
     clamps `opts`, but the chart passes defaults, so the "editable in settings" part of
     the spec is cut. Building a settings UI is a separate piece of work.
  2. **The panel is a desk card,** mounted with the existing `mountCard(pane, box,
     'stack')` used by the Ichimoku, CPR and trail cards, rather than a new bottom-right
     `.stage-info` box. It follows the desk's card dock and card-mode UI.

---

### Task 1: `stage_analysis.js` compute module

**Files:**
- Create: `tools/stage_analysis.js`
- Test: `tools/test_stage_analysis.py`

**Interfaces:**
- Produces: `StageAnalysis.compute(bars, bench, opts)` and `StageAnalysis.clampOpts(opts)`.
  - `bars`: `[{time:<unix sec>, open, high, low, close, volume}]`, ascending.
  - `bench`: `null`, or `[{time, close:number|null}]` the same length as `bars`.
  - `opts`: any subset of the defaults, plus `todayIST: 'YYYY-MM-DD'` (optional; when
    missing, every bar counts as complete).
  - Returns `{opts, sma[], slopePct[], stage[], undetermined[], changes[], boxes[], rs[],
    volRatio[], summary}`:
    - `changes[i]` is `{idx, time, from, to, label}`;
    - `boxes[i]` is `{stage, startIdx, endIdx, startTime, endTime, high, low}`;
    - `summary` is `{stage, name, meaning, undetermined, weeksInStage, slopePct,
      priceVsMaPct, box, rs, volRatio, inProgress, provisionalStage}`.
  - Also exports `NAMES`, `MEANING` (keyed 1–4) and `DEFAULTS`.

**Acceptance Criteria:**
- All 13 spec test cases pass: rising→2; 2→flat→3 and 4→flat→1; flicker suppressed at
  confirm 2 but not at confirm 1; box = run max/min; volume-breakout label and its
  absence; "(no base)" on 4→2 and never "volume breakout"; first-stage undetermined
  handling; partial last week never confirms; clamping with no NaN; Mansfield RS
  hand-computed, all null with no bench, null before the bench's first print; warm-up
  null below 34; no look-ahead on prefixes.
- `node -e "require('./tools/stage_analysis.js')"` defines `StageAnalysis` on
  `globalThis`.

- [ ] **Step 1: Write the failing tests**

Create `tools/test_stage_analysis.py`:

```python
"""stage_analysis.js (bead 90g) — weekly Weinstein stages, run through node like test_fvg_inversion.py."""
from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
from pathlib import Path

import pytest

MOD = str(Path(__file__).resolve().parent / "stage_analysis.js").replace("\\", "/")
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

T0 = 1700438400          # 2023-11-20, a Monday, 00:00 UTC
WEEK = 604800
FAST = {"maLen": 5, "slopeLen": 1, "flatPct": 0.5, "confirm": 2, "volLen": 10, "rsLen": 10}


def run(bars, bench=None, opts=None, raw_opts: str | None = None):
    o = raw_opts if raw_opts is not None else json.dumps(opts or {})
    js = (f"require({MOD!r}); process.stdout.write(JSON.stringify("
          f"StageAnalysis.compute({json.dumps(bars)}, {json.dumps(bench)}, {o})));")
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def mk(closes, vols=None, spread=0.01):
    vols = vols or [1.0] * len(closes)
    return [{"time": T0 + i * WEEK, "open": c, "high": c * (1 + spread), "low": c * (1 - spread),
             "close": c, "volume": v} for i, (c, v) in enumerate(zip(closes, vols))]


def rising(n, start=100.0, g=1.03):
    return [start * g ** i for i in range(n)]


def test_rising_series_is_stage_2_from_first_staged_bar():
    r = run(mk(rising(30)), opts=FAST)
    first = 6                                    # maLen + slopeLen
    assert all(s is None for s in r["stage"][:first])
    assert r["stage"][first] == 2 and r["undetermined"][first] is False
    assert r["changes"] == []                    # the first stage never gets a marker


def test_flat_after_2_is_3_and_flat_after_4_is_1():
    up = run(mk(rising(15) + [rising(15)[-1]] * 15), opts=FAST)
    assert any(c["from"] == 2 and c["to"] == 3 for c in up["changes"])
    down = run(mk(rising(15, g=0.97) + [rising(15, g=0.97)[-1]] * 15), opts=FAST)
    assert down["stage"][6] == 4
    assert any(c["from"] == 4 and c["to"] == 1 for c in down["changes"])


def test_one_week_flicker_needs_confirmation():
    closes = rising(30)
    closes[20] = closes[19] * 0.9               # one bad week inside an uptrend
    assert run(mk(closes), opts=FAST)["changes"] == []
    assert run(mk(closes), opts={**FAST, "confirm": 1})["changes"] != []   # proves the test bites


BASE = rising(15, start=150, g=0.97) + [100, 102, 98, 101, 99, 103, 100, 97, 101, 100, 102, 99, 100, 101, 100]
BREAK = [106 * 1.06 ** i for i in range(10)]


def test_box_is_run_high_and_low():
    bars = mk(BASE + BREAK)
    r = run(bars, opts=FAST)
    for b in r["boxes"]:
        idx = range(b["startIdx"], b["endIdx"] + 1)
        assert all(r["stage"][i] == b["stage"] for i in idx)
        assert b["high"] == max(bars[i]["high"] for i in idx)
        assert b["low"] == min(bars[i]["low"] for i in idx)
    assert any(b["stage"] == 1 for b in r["boxes"])


def test_volume_breakout_label_needs_volume_and_box_break():
    closes = BASE + BREAK
    loud = [1.0] * len(BASE) + [10.0] * len(BREAK)
    r = run(mk(closes, loud), opts=FAST)
    c12 = [c for c in r["changes"] if c["from"] == 1 and c["to"] == 2]
    assert c12 and c12[0]["label"] == "Stage 2 · volume breakout"
    quiet = run(mk(closes), opts=FAST)
    q12 = [c for c in quiet["changes"] if c["from"] == 1 and c["to"] == 2]
    assert q12 and q12[0]["label"] == "Stage 2"


def test_direct_4_to_2_is_no_base_and_never_a_breakout():
    closes = rising(15, start=150, g=0.95) + rising(8, start=120, g=1.2)
    loud = [1.0] * 15 + [10.0] * 8
    r = run(mk(closes, loud), opts=FAST)
    c42 = [c for c in r["changes"] if c["from"] == 4 and c["to"] == 2]
    assert c42, r["changes"]                     # if the series does not jump, change the numbers, not this
    assert c42[0]["label"] == "Stage 2 (no base)"
    assert all("volume" not in c["label"] for c in r["changes"] if c["from"] != 1)


def test_first_stage_guess_is_undetermined_and_unmarked():
    flat = [100.0] * 30                          # flat SMA, no prior stage -> guessed 1 or 3
    r = run(mk(flat), opts=FAST)
    assert r["stage"][6] in (1, 3) and r["undetermined"][6] is True
    assert r["summary"]["undetermined"] is True and r["changes"] == []
    assert run(mk(rising(30)), opts=FAST)["undetermined"][6] is False


def test_partial_last_week_never_confirms():
    closes = rising(20) + [rising(20)[-1] * 0.5]     # last week crashes
    bars = mk(closes)
    last_week = "2024-04-08"                         # utc date of bar 20 (T0 + 20 weeks)
    done = run(bars, opts={**FAST, "confirm": 1, "todayIST": "2030-01-01"})
    assert any(c["idx"] == 20 for c in done["changes"])
    live = run(bars, opts={**FAST, "confirm": 1, "todayIST": last_week})
    assert all(c["idx"] < 20 for c in live["changes"])
    assert live["stage"][20] is None
    assert live["summary"]["inProgress"] is True and live["summary"]["provisionalStage"] in (1, 2, 3, 4)


def test_bad_options_are_clamped_and_never_nan():
    raw = "{maLen: 0, slopeLen: -3, flatPct: 1e9, confirm: NaN, volLen: Infinity, volMult: 'x', rsLen: 9999}"
    r = run(mk(rising(150)), raw_opts=raw)
    assert r["opts"] == {"maLen": 5, "slopeLen": 1, "flatPct": 10, "confirm": 2, "volLen": 10,
                         "volMult": 1.5, "rsLen": 104, "todayIST": None}
    assert all(s is None or s in (1, 2, 3, 4) for s in r["stage"])


def test_mansfield_rs_matches_hand_value_and_nulls():
    closes = rising(40)
    bench = [{"time": T0 + i * WEEK, "close": 100.0} for i in range(40)]
    r = run(mk(closes), bench, FAST)
    ratio = [c / 100.0 for c in closes]
    want = (ratio[-1] / (sum(ratio[-10:]) / 10) - 1) * 100
    assert math.isclose(r["rs"][-1], want, rel_tol=1e-9)
    assert all(v is None for v in run(mk(closes), None, FAST)["rs"])
    lead = [{"time": b["time"], "close": None if i < 12 else 100.0} for i, b in enumerate(bench)]
    rl = run(mk(closes), lead, FAST)["rs"]
    assert all(v is None for v in rl[:21]) and rl[21] is not None


def test_warm_up_with_defaults():
    r = run(mk(rising(60)))
    assert all(s is None for s in r["stage"][:34]) and r["stage"][34] == 2
    assert r["summary"]["name"] == "Advancing" and r["summary"]["weeksInStage"] == 60 - 34


def test_no_look_ahead_on_prefixes():
    rnd = random.Random(7)
    closes, p = [], 100.0
    for _ in range(90):
        p *= 1 + rnd.gauss(0, 0.04)
        closes.append(p)
    bars = mk(closes, [rnd.uniform(1, 3) for _ in closes])
    bench = [{"time": b["time"], "close": 100 + i * 0.3} for i, b in enumerate(bars)]
    opts = {"maLen": 10, "slopeLen": 2, "confirm": 2, "rsLen": 20}
    full = run(bars, bench, opts)
    for k in (40, 55, 70, 85):
        part = run(bars[:k], bench[:k], opts)
        assert part["stage"] == full["stage"][:k]
        assert part["rs"] == full["rs"][:k]
        assert part["changes"] == [c for c in full["changes"] if c["idx"] < k]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd tools && py -3 -m pytest test_stage_analysis.py -q`
Expected: every test FAILS, with node erroring `Cannot find module …stage_analysis.js`.

- [ ] **Step 3: Write the module**

Create `tools/stage_analysis.js`:

```js
/*!
 * stage_analysis.js — weekly Weinstein stage analysis (bead 90g).
 *
 * Pure computation; no DOM or chart dependency (drawing lives in chart_dashboard.html:
 * drawStage). Same IIFE/global shape as fvg.js so node tests can require() it.
 *
 * DISPLAY ONLY. Stage analysis is unmeasured on this desk; nothing here is a signal.
 * Spec: docs/superpowers/specs/2026-12-11-weinstein-stage-indicator-design.md
 *
 * StageAnalysis.compute(bars, bench, opts) -> see the spec's Unit 1.
 */
(function (global) {
  'use strict';

  const DEFAULTS = { maLen: 30, slopeLen: 4, flatPct: 0.75, confirm: 2, volLen: 10, volMult: 1.5, rsLen: 52 };
  const RANGES = { maLen: [5, 100], slopeLen: [1, 26], flatPct: [0, 10], confirm: [1, 8],
                   volLen: [2, 52], volMult: [1, 10], rsLen: [10, 104] };
  const INTEGER = new Set(['maLen', 'slopeLen', 'confirm', 'volLen', 'rsLen']);
  const NAMES = { 1: 'Basing', 2: 'Advancing', 3: 'Topping', 4: 'Declining' };
  const MEANING = {
    1: 'Sideways after a decline; the 30-week SMA has stopped falling.',
    2: 'Uptrend: price above a rising 30-week SMA.',
    3: 'Stalling after an uptrend; the 30-week SMA has stopped rising.',
    4: 'Downtrend: price below a falling 30-week SMA.',
  };

  function clampOpts(o) {
    const out = {};
    for (const k of Object.keys(DEFAULTS)) {
      const v = o ? o[k] : undefined;
      const [lo, hi] = RANGES[k];
      let x = (typeof v === 'number' && Number.isFinite(v)) ? Math.min(hi, Math.max(lo, v)) : DEFAULTS[k];
      if (INTEGER.has(k)) x = Math.round(x);
      out[k] = x;
    }
    out.todayIST = (o && typeof o.todayIST === 'string') ? o.todayIST : null;
    return out;
  }

  // Simple moving average; a window holding any null/non-finite value gives null.
  function sma(vals, n) {
    const out = new Array(vals.length).fill(null);
    for (let i = n - 1; i < vals.length; i++) {
      let s = 0, ok = true;
      for (let j = i - n + 1; j <= i; j++) {
        const v = vals[j];
        if (v == null || !Number.isFinite(v)) { ok = false; break; }
        s += v;
      }
      if (ok) out[i] = s / n;
    }
    return out;
  }

  function utcDate(sec) { return new Date(sec * 1000).toISOString().slice(0, 10); }
  function addDays(iso, d) { return new Date(Date.parse(iso + 'T00:00:00Z') + d * 86400000).toISOString().slice(0, 10); }

  // Only the last bar can be in progress. A weekly bar is stamped at its week start
  // (Monday, or Sunday-evening UTC for an IST Monday open), so start + 6 days is on or
  // after that week's Saturday in IST: conservative, never early.
  function lastBarComplete(bars, todayIST) {
    if (!todayIST || !bars.length) return true;
    return todayIST >= addDays(utcDate(bars[bars.length - 1].time), 6);
  }

  function rawStage(c, m, sl, flat, prev) {
    if (m == null || sl == null) return null;
    if (c > m && sl > flat) return 2;
    if (c < m && sl < -flat) return 4;
    if (prev === 2 || prev === 3) return 3;
    if (prev === 4 || prev === 1) return 1;
    return c <= m ? 1 : 3;                      // no prior stage: a guess, flagged undetermined
  }

  function compute(bars, bench, opts) {
    const o = clampOpts(opts);
    const n = bars.length;
    const close = bars.map(b => b.close), vol = bars.map(b => b.volume);
    const ma = sma(close, o.maLen);
    const slopePct = new Array(n).fill(null);
    for (let i = o.slopeLen; i < n; i++) {
      if (ma[i] != null && ma[i - o.slopeLen] != null) slopePct[i] = (ma[i] / ma[i - o.slopeLen] - 1) * 100;
    }
    const warm = o.maLen + o.slopeLen;
    const complete = lastBarComplete(bars, o.todayIST);
    const lastFull = complete ? n - 1 : n - 2;

    // ── confirmed stages over completed weeks ──
    const stage = new Array(n).fill(null), undetermined = new Array(n).fill(false), changes = [];
    let cur = null, curUndet = false, pend = null, pendCount = 0;
    for (let i = warm; i <= lastFull; i++) {
      const r = rawStage(close[i], ma[i], slopePct[i], o.flatPct, cur);
      if (r === null) continue;
      if (cur === null) {
        cur = r; curUndet = (r === 1 || r === 3);
      } else if (r === cur) {
        pend = null; pendCount = 0;
      } else {
        if (r === pend) pendCount++; else { pend = r; pendCount = 1; }
        if (pendCount >= o.confirm) {
          changes.push({ idx: i, time: bars[i].time, from: cur, to: r, label: null });
          cur = r; curUndet = false; pend = null; pendCount = 0;
        }
      }
      stage[i] = cur; undetermined[i] = curUndet;
    }

    // ── boxes: runs of confirmed Stage 1 / Stage 3 ──
    const boxes = [];
    for (let i = 0; i < n; i++) {
      const s = stage[i];
      if (s !== 1 && s !== 3) continue;
      const last = boxes[boxes.length - 1];
      if (last && last.stage === s && last.endIdx === i - 1) {
        last.endIdx = i; last.endTime = bars[i].time;
        last.high = Math.max(last.high, bars[i].high); last.low = Math.min(last.low, bars[i].low);
      } else {
        boxes.push({ stage: s, startIdx: i, endIdx: i, startTime: bars[i].time, endTime: bars[i].time,
                     high: bars[i].high, low: bars[i].low });
      }
    }

    // ── volume ratio: this week vs the previous volLen weeks ──
    const volRatio = new Array(n).fill(null);
    for (let i = o.volLen; i < n; i++) {
      let s = 0;
      for (let j = i - o.volLen; j < i; j++) s += vol[j];
      const avg = s / o.volLen;
      if (avg > 0) volRatio[i] = vol[i] / avg;
    }

    // ── change labels ──
    for (const c of changes) {
      if ((c.from === 4 && c.to === 2) || (c.from === 2 && c.to === 4)) {
        c.label = `Stage ${c.to} (no base)`;
      } else if (c.from === 1 && c.to === 2) {
        const box = boxes.find(b => b.stage === 1 && b.endIdx === c.idx - 1);
        const loud = volRatio[c.idx] != null && volRatio[c.idx] >= o.volMult;
        c.label = (box && close[c.idx] > box.high && loud) ? 'Stage 2 · volume breakout' : 'Stage 2';
      } else {
        c.label = `Stage ${c.to}`;
      }
    }

    // ── Mansfield RS ──
    const rs = new Array(n).fill(null);
    if (bench && bench.length === n) {
      const ratio = bars.map((b, i) => {
        const r = bench[i] && bench[i].close;
        return (r != null && r > 0 && b.close > 0) ? b.close / r : null;
      });
      const rsma = sma(ratio, o.rsLen);
      for (let i = 0; i < n; i++) if (ratio[i] != null && rsma[i] != null) rs[i] = (ratio[i] / rsma[i] - 1) * 100;
    }

    // ── summary ──
    const L = lastFull;
    const sL = L >= 0 ? stage[L] : null;
    let weeks = 0;
    if (sL != null) for (let i = L; i >= 0 && stage[i] === sL; i--) weeks++;
    const boxL = boxes.find(b => b.startIdx <= L && b.endIdx === L) || null;
    const summary = {
      stage: sL, name: sL ? NAMES[sL] : null, meaning: sL ? MEANING[sL] : null,
      undetermined: sL != null && undetermined[L],
      weeksInStage: weeks,
      slopePct: L >= 0 ? slopePct[L] : null,
      priceVsMaPct: (L >= 0 && ma[L] != null) ? (close[L] / ma[L] - 1) * 100 : null,
      box: boxL ? { low: boxL.low, high: boxL.high } : null,
      rs: L >= 0 ? rs[L] : null,
      volRatio: L >= 0 ? volRatio[L] : null,
      inProgress: !complete,
      provisionalStage: (!complete && n - 1 >= warm)
        ? rawStage(close[n - 1], ma[n - 1], slopePct[n - 1], o.flatPct, cur) : null,
    };

    return { opts: o, sma: ma, slopePct, stage, undetermined, changes, boxes, rs, volRatio, summary };
  }

  global.StageAnalysis = { VERSION: '1.0.0', compute, clampOpts, NAMES, MEANING, DEFAULTS };
})(typeof window !== 'undefined' ? window : globalThis);
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd tools && py -3 -m pytest test_stage_analysis.py -q`
Expected: 13 passed. If a **synthetic series** fails to produce the transition its test
needs (`test_direct_4_to_2…`, `test_volume_breakout…`), print `r["stage"]` and adjust the
series numbers until it does. **Never weaken an assertion** to make a test pass.

- [ ] **Step 5: Commit**

```bash
git add tools/stage_analysis.js tools/test_stage_analysis.py
git commit -m "feat(chart): stage_analysis.js weekly Weinstein stage compute (Trading_Bramha-90g)"
```

---

### Task 2: Shared `fetchBenchmarkAligned` helper (RS vs Benchmark unchanged)

**Files:**
- Modify: `tools/chart_dashboard.html`, in `fetchRsData` (currently near line 12290,
  starting `async function fetchRsData(pane, bars) {`).

**Interfaces:**
- Produces: `async fetchBenchmarkAligned(pane, bars) -> {ref: '^NSEI'|'BTC', rows:[{time,
  close, ref:number|null}]}`, with one row per main bar.
  - A missing benchmark bar carries the last known close forward.
  - `ref` is **null** before the benchmark's first print; it does not borrow.
  - The fetch is cached per `ref|tf|bars` for 5 minutes. A failed fetch is not cached.
- Consumes: the existing globals `SERVER`, `TF_BARS`.

**Acceptance Criteria:**
- RS vs Benchmark data is **identical** (same JSON) before and after the change for all
  six cases: RELIANCE.NS, JAYNECOIND.NS (has gaps against NIFTY; B-1) and one crypto
  symbol (the `BTC` benchmark path), each on `1d` and `1w`.
- Opening a second pane on the same symbol and timeframe within 5 minutes makes no second
  `^NSEI` request (checked with `read_network_requests`).
- No console errors.

- [ ] **Step 1: Capture the RS baseline before changing anything**

Start the chart: `preview_start {name: "chart"}`. If `.claude/launch.json` has no chart
entry, add one with `"runtimeExecutable": "py", "runtimeArgs": ["-3",
"tools/chart_server.py"]` and the port `chart_server.py` binds (check its `app.run`).
Find the panes array name with `grep -n "const panes\|let panes\|PANES" tools/chart_dashboard.html`
(written `PANES` below). Load RELIANCE.NS on `1d`, turn on **RS vs Benchmark**, then run:

```js
JSON.stringify(PANES[0].subCharts.rs.series.data())
```

Save the output to the scratchpad file `rs_before_RELIANCE_1d.json`. Repeat for each of the
six cases: RELIANCE.NS, JAYNECOIND.NS and one crypto symbol from the chart's symbol list
(e.g. `BTC-USD` or whatever `/api/symbols` lists), each on `1d` and `1w`. Save them as
`rs_before_<SYMBOL>_<tf>.json`.

- [ ] **Step 2: Add the helper above `fetchRsData`**

```js
// ── Shared benchmark (RS vs Benchmark + Stage Analysis) ───────────────────────
// One fetch and one alignment for both consumers. Rows are on the FULL main-bar
// grid (see padToBars / B-1 for why a subset breaks pane sync). A bar the
// benchmark did not print carries its last known close forward; bars before its
// FIRST print get ref = null and each caller decides (RS borrows the first close
// for drawing; Mansfield RS stays null rather than invent a ratio).
const BENCH_TTL_MS = 5 * 60 * 1000;
const _benchCache = new Map();   // `${ref}|${tf}|${n}` -> {t, p: Promise<refBars[]>}
function benchRefSymbol(sym) {
  return (sym.endsWith('.NS') || sym.endsWith('.BO')) ? '^NSEI' : 'BTC';
}
async function fetchBenchmarkAligned(pane, bars) {
  const ref = benchRefSymbol(pane.symbol);
  const n = TF_BARS[pane.tf] || 300;
  const key = `${ref}|${pane.tf}|${n}`;
  const hit = _benchCache.get(key);
  if (!hit || Date.now() - hit.t > BENCH_TTL_MS) {
    const p = fetch(`${SERVER}/api/ohlcv?symbol=${encodeURIComponent(ref)}&timeframe=${pane.tf}&bars=${n}`)
      .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(d => d.bars || []);
    p.catch(() => _benchCache.delete(key));
    _benchCache.set(key, {t: Date.now(), p});
  }
  const refBars = await _benchCache.get(key).p;
  const refMap = new Map(refBars.map(b => [b.time, b.close]));
  let lastRef = null;
  const rows = bars.map(b => {
    const rv = refMap.get(b.time);
    if (rv !== undefined && rv > 0) lastRef = rv;
    return {time: b.time, close: b.close, ref: lastRef};
  });
  return {ref, rows};
}
```

- [ ] **Step 3: Make `fetchRsData` use it**

Replace the body of `fetchRsData`, from its first line `const sym = pane.symbol;` down to
and including the loop `for (const r of rows) if (r.ref === null) r.ref = firstRef;`, with
the code below. Keep **everything after that loop unchanged** (the `pairs`, `base`,
`rsData` and `setData` lines and the `catch`):

```js
  try {
    const {ref, rows} = await fetchBenchmarkAligned(pane, bars);
    if (!pane.subCharts.rs) return;
    // Leading bars before the benchmark's first print borrow its first close so the
    // RS line spans the full grid (unchanged behaviour; see the B-1 note above).
    const firstRef = rows.find(r => r.ref !== null)?.ref;
    if (!firstRef) return;
    for (const r of rows) if (r.ref === null) r.ref = firstRef;
```

Make sure the original `try {` line is not duplicated, and that `ref` is still defined
for `` `RS vs ${ref}` ``.

- [ ] **Step 4: Verify that RS output is identical**

Reload the page (`window.location.reload()`) and capture the same data on `1d` and `1w`
for all six cases as in Step 1, saving them as `rs_after_<SYMBOL>_<tf>.json`. Compare each
pair in the scratchpad:

```bash
py -3 -c "import json,sys; a,b=(json.load(open(f)) for f in sys.argv[1:]); print('IDENTICAL' if a==b else 'DIFFERENT')" rs_before_RELIANCE_1d.json rs_after_RELIANCE_1d.json
```

Expected: `IDENTICAL` for all six pairs. Then open a second pane on the same symbol
and timeframe, and use `read_network_requests` with `urlPattern: "NSEI"` to confirm one
request, not two. Check `read_console_messages` with `onlyErrors: true`: there should be
none.

- [ ] **Step 5: Commit**

```bash
git add tools/chart_dashboard.html
git commit -m "refactor(chart): shared cached fetchBenchmarkAligned; RS output identical (Trading_Bramha-90g)"
```

---

### Task 3: Chart wiring — draw stages on `1w`, card, tooltip, wiki note

**Files:**
- Modify `tools/chart_dashboard.html` at these anchors:
  - `<script src="/fvg.js"></script>` (≈ line 49);
  - the indicator registry line `{key:'ichimoku', …}` (≈ line 1915);
  - `function renderIchimokuCard(pane, ik) {` (≈ line 2628);
  - `applyIndicators` (`function applyIndicators(pane) {`, ≈ line 4633);
  - the series-creation `switch`, at its `case 'ichimoku':` (≈ line 4900);
  - the data `switch`, at its `case 'ichimoku': {` (≈ line 5070);
  - `resetPaneVisuals` (≈ line 5844).
- Modify `trading-wiki/wiki/concepts/Stage-Analysis.md` (add a section) and
  `trading-wiki/wiki/log.md`.
- Possibly modify `tools/sw.js` (Step 6).

**Interfaces:**
- Consumes:
  - `StageAnalysis.compute`, `StageAnalysis.NAMES` and `StageAnalysis.MEANING` (Task 1);
  - `fetchBenchmarkAligned` (Task 2);
  - the existing helpers `addLine(pane, color, width, style)`, `padToBars(series, bars)`,
    `setPaneMarkers(pane, source, markers)` and `mountCard(pane, el, 'stack')`.
- Produces: `drawStage(pane, bars, st)`, `bindStageTip(pane)`,
  `renderStageCard(pane, st, note)`, `clearStage(pane)`, `stageTodayIST()`, `STAGE_BAND`.

**Acceptance Criteria:**
- **On `1w`** (one real NSE stock, e.g. RAMKRISHNA.NS or RELIANCE.NS):
  - the SMA line is coloured by slope;
  - stage bands span the history, with the first guessed stage faded;
  - markers show only at real changes;
  - dashed box lines appear on Stage 1/3 runs;
  - the card shows stage, weeks in stage, slope %, price vs SMA %, box, Mansfield RS,
    volume ×, the in-progress week (on weekdays), and the "unmeasured" footer;
  - hovering a marker shows "Stage change (unmeasured on this desk)".
- **On `1d`:** the row is greyed out with the title "Weekly only. Switch to 1W", and
  nothing is drawn. If the indicator was already on, the card says "Weekly only. Switch
  to 1W", and switching back to `1w` redraws it.
- Unchecking the indicator removes the line, bands, boxes, markers, card and tooltip.
- No console errors; `/stage_analysis.js` is served (200); and the stage, FVG and chart
  page tests all pass.
- A screenshot of the `1w` chart is taken as proof.

- [ ] **Step 1: Load the module and register the indicator**

After `<script src="/fvg.js"></script>` add:

```html
<!-- Weekly Weinstein stage analysis (bead 90g) — pure computation module, see stage_analysis.js -->
<script src="/stage_analysis.js"></script>
```

After the `{key:'ichimoku', …},` registry line add:

```js
  {key:'stage',     label:'Stage Analysis (Weinstein, 30-wk) · 1W only', group:'Trend & Bands', color:'#26a69a', alias:'weinstein stage analysis 30 week sma mansfield basing advancing topping declining weekly'},
```

- [ ] **Step 2: Add the drawing helpers**

Add these above `function renderIchimokuCard(pane, ik) {`:

```js
// ── Stage Analysis (Weinstein, weekly) — bead 90g ─────────────────────────────
// Display only: stage analysis is unmeasured on this desk. Drawn on 1w only.
const STAGE_BAND = {1: 'rgba(255,193,7,', 2: 'rgba(38,166,154,', 3: 'rgba(255,152,0,', 4: 'rgba(239,83,80,'};
const STAGE_TIP = 'Stage change (unmeasured on this desk)';

function stageTodayIST() {
  return new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Kolkata'}).format(new Date());
}

function clearStage(pane) {
  (pane.stageBoxSeries || []).forEach(s => { try { pane.chart.removeSeries(s); } catch {} });
  pane.stageBoxSeries = [];
  const s = pane.indSeries && pane.indSeries.stage;
  if (s) s.forEach(x => { try { x.setData([]); } catch {} });
  setPaneMarkers(pane, 'stage', null);
  pane.stageChanges = null;
  if (pane.stageTipEl) pane.stageTipEl.style.display = 'none';
  const box = pane.el.querySelector('.stage-status');
  if (box) box.style.display = 'none';
}

function drawStage(pane, bars, st) {
  const s = pane.indSeries.stage;
  if (!s) return;
  const [maLine, band] = s;
  const flat = st.opts.flatPct;
  maLine.setData(padToBars(bars.flatMap((b, i) => st.sma[i] == null ? [] : [{
    time: b.time, value: st.sma[i],
    color: st.slopePct[i] == null ? '#8b949e'
         : st.slopePct[i] > flat ? '#26a69a' : st.slopePct[i] < -flat ? '#ef5350' : '#8b949e',
  }]), bars));
  // Full-height background: a histogram on its own hidden 0..1 scale, one bar per week.
  // It paints OVER the candles (series draw in add order), hence the low alpha.
  band.setData(bars.map((b, i) => st.stage[i]
    ? {time: b.time, value: 1, color: STAGE_BAND[st.stage[i]] + (st.undetermined[i] ? '0.04)' : '0.08)')}
    : {time: b.time, value: 0, color: 'rgba(0,0,0,0)'}));
  (pane.stageBoxSeries || []).forEach(x => { try { pane.chart.removeSeries(x); } catch {} });
  pane.stageBoxSeries = [];
  st.boxes.forEach(bx => {
    if (bx.endIdx === bx.startIdx) return;
    const col = bx.stage === 1 ? '#ffc107' : '#ff9800';
    [bx.high, bx.low].forEach(v => {
      const ln = addLine(pane, col, 1, 2);
      ln.setData([{time: bx.startTime, value: v}, {time: bx.endTime, value: v}]);
      pane.stageBoxSeries.push(ln);
    });
  });
  setPaneMarkers(pane, 'stage', st.changes.map(c => ({
    time: c.time, position: (c.to === 1 || c.to === 2) ? 'belowBar' : 'aboveBar',
    color: '#8b949e', shape: 'square', text: c.label,
  })));
  pane.stageChanges = new Set(st.changes.map(c => c.time));
  bindStageTip(pane);
  renderStageCard(pane, st, null);
}

function bindStageTip(pane) {
  if (pane._stageTipBound) return;
  pane._stageTipBound = true;
  const host = pane.el.querySelector('.chart-main');
  const tip = document.createElement('div');
  tip.className = 'stage-tip';
  tip.style.cssText = 'position:absolute;z-index:30;pointer-events:none;display:none;' +
    'background:rgba(20,22,28,0.9);color:#e6e6e6;border:1px solid #444;border-radius:4px;' +
    'padding:2px 6px;font:11px/1.4 system-ui,sans-serif;white-space:nowrap';
  tip.textContent = STAGE_TIP;
  host.appendChild(tip);
  pane.stageTipEl = tip;
  pane.chart.subscribeCrosshairMove(param => {
    const on = pane.indicators.has('stage') && pane.stageChanges && param.point && param.time &&
               pane.stageChanges.has(param.time);
    tip.style.display = on ? 'block' : 'none';
    if (on) { tip.style.left = (param.point.x + 12) + 'px'; tip.style.top = (param.point.y + 12) + 'px'; }
  });
}

function renderStageCard(pane, st, note) {
  let box = pane.el.querySelector('.stage-status');
  if (!pane.indicators.has('stage')) { if (box) box.style.display = 'none'; return; }
  if (!box) {
    box = document.createElement('div');
    box.className = 'trail-status stage-status';
    mountCard(pane, box, 'stack');
  }
  const f = (v, d = 1, sfx = '%') => (v == null || !Number.isFinite(v)) ? '—'
    : (v >= 0 && sfx === '%' ? '+' : '') + v.toFixed(d) + sfx;
  const lines = ['<div class="svol-head">Stage Analysis (Weinstein, 30-wk)</div>'];
  if (note) {
    lines.push(`<div class="sbc-note">${note}</div>`);
  } else if (st && st.summary.stage) {
    const sm = st.summary;
    const name = sm.undetermined ? 'undetermined base' : `Stage ${sm.stage} · ${StageAnalysis.NAMES[sm.stage]}`;
    lines.push(`<div class="sbc-note"><b>${name}</b></div>`);
    if (!sm.undetermined) lines.push(`<div class="sbc-note">${StageAnalysis.MEANING[sm.stage]}</div>`);
    lines.push(`<div class="sbc-note">Weeks in stage: ${sm.weeksInStage}</div>`);
    lines.push(`<div class="sbc-note">30-wk SMA slope (4 wk): ${f(sm.slopePct, 2)}</div>`);
    lines.push(`<div class="sbc-note">Price vs SMA: ${f(sm.priceVsMaPct, 1)}</div>`);
    lines.push(`<div class="sbc-note">Stage box: ${sm.box ? sm.box.low.toFixed(2) + '–' + sm.box.high.toFixed(2) : '—'}</div>`);
    lines.push(`<div class="sbc-note">Mansfield RS vs NIFTY (52 wk): ${f(sm.rs, 1)}</div>`);
    lines.push(`<div class="sbc-note">Weekly volume vs 10-wk avg: ${f(sm.volRatio, 2, '×')}</div>`);
    if (sm.inProgress && sm.provisionalStage) {
      lines.push(`<div class="sbc-note">This week (in progress): Stage ${sm.provisionalStage}?</div>`);
    }
  } else {
    lines.push('<div class="sbc-note">Not enough weekly history yet (needs 34 weeks).</div>');
  }
  lines.push('<div class="sbc-note" style="opacity:0.6">Unmeasured on this desk: context, not a signal. ' +
             'Stage changes confirm after 2 completed weeks.</div>');
  box.innerHTML = lines.join('');
  box.style.display = 'block';
}
```

`note` is always one of the fixed strings in this file, never feed text.

- [ ] **Step 3: Create the series**

In the series-creation `switch`, directly above `case 'ichimoku':`, add:

```js
      case 'stage': {
        const band = pane.chart.addHistogramSeries({
          priceScaleId: 'stageband', priceLineVisible: false, lastValueVisible: false, base: 0,
        });
        pane.chart.priceScale('stageband').applyOptions({scaleMargins: {top: 0, bottom: 0}, visible: false});
        pane.indSeries[key] = [addLine(pane, '#8b949e', 2), band];   // [0] 30-wk SMA, [1] stage band
        break;
      }
```

- [ ] **Step 4: Feed the data, gated to `1w`**

In the data `switch`, directly above `case 'ichimoku': {`, add:

```js
      case 'stage': {
        if (pane.tf !== '1w') {
          clearStage(pane);
          renderStageCard(pane, null, 'Weekly only. Switch to 1W');
          break;
        }
        const draw = bench => {
          if (!pane.indicators.has('stage') || pane.tf !== '1w' || pane.bars !== bars) return;
          drawStage(pane, bars, StageAnalysis.compute(bars, bench, {todayIST: stageTodayIST()}));
        };
        draw(null);   // stages draw at once; Mansfield RS fills in when NIFTY arrives
        fetchBenchmarkAligned(pane, bars)
          .then(({rows}) => draw(rows.map(r => ({time: r.time, close: r.ref}))))
          .catch(e => console.warn('Stage Analysis benchmark fetch failed:', e));
        break;
      }
```

- [ ] **Step 5: Teardown, plus greying out the row off `1w`**

In `applyIndicators`, directly after the line `applyEtfMode(pane, isLikelyLiquidETF(bars));`,
add:

```js
  // Stage Analysis is weekly-only (bead 90g). Grey the row off 1w unless it is
  // already on (a disabled row cannot be unticked), and tear it down when off.
  const stageChk = pane.el.querySelector('.ind-panel .ind-chk[data-key="stage"]');
  const stageRow = stageChk && stageChk.closest('.ind-row');
  if (stageRow) {
    stageRow.classList.toggle('ind-disabled', pane.tf !== '1w' && !pane.indicators.has('stage'));
    stageRow.title = pane.tf === '1w' ? '' : 'Weekly only. Switch to 1W';
  }
  if (!pane.indicators.has('stage')) clearStage(pane);
```

In `resetPaneVisuals`, add `clearStage` to the list of clear functions, just after
`clearOiWalls`:

```js
   clearLiquidity, clearOiWalls, clearStage].forEach(fn => { try { fn(pane); } catch {} });
```

- [ ] **Step 6: Verify in the browser**

1. Reload the Chart Tool (`window.location.reload()`). Run `read_network_requests` with
   `urlPattern: "stage_analysis"` and expect 200. Also fetch an unreferenced module,
   `await fetch('/nope.js').then(r => r.status)`, and expect **404**: the module allow-list
   is unchanged.
2. Load RAMKRISHNA.NS (or RELIANCE.NS) on `1w` and turn on "Stage Analysis". Check the
   card text with `read_page`. Hover a marker with `computer hover` at its coordinates
   and confirm the tooltip text appears. Take a screenshot on **both** the dark and the
   light chart theme. The bands (alpha 0.08) must read as bands without washing out
   candle colours; raise the alpha only if they get lost.
3. Switch to `1d`. The row's title should be "Weekly only. Switch to 1W", and with the
   indicator still on, the card should say "Weekly only. Switch to 1W". Check with
   `javascript_tool`:
   `PANES[0].indSeries.stage[1].data().length === 0 && PANES[0].stageBoxSeries.length === 0`
   should give `true`. Switch back to `1w`: it should redraw.
4. Untick the indicator: the card is gone, there are no stage markers, and
   `PANES[0].indSeries.stage` is undefined.
5. `read_console_messages` with `onlyErrors: true` should be empty.

Check whether `tools/sw.js` caches modules with a fixed list. If it does, add
`/stage_analysis.js` to that list; code is served network-first per the PWA memory.
Verify through the same URL the user opens.

- [ ] **Step 7: Run the tests**

Run: `cd tools && py -3 -m pytest test_stage_analysis.py test_fvg_inversion.py -q` plus any
chart page tests found with `grep -l "chart_dashboard" test_*.py`.
Expected: all pass. A failure that existed before this work and has nothing to do with
it is reported, not fixed.

- [ ] **Step 8: Wiki note**

In `trading-wiki/wiki/concepts/Stage-Analysis.md`, add before `## Related Concepts`:

```markdown
## On the Desk (2026-12-11)

- **Chart Tool, 1W only:** "Stage Analysis (Weinstein, 30-wk)" draws Weinstein's weekly
  stages from a 30-week SMA, its 4-week slope (±0.75% = flat) and the previous stage. A
  change confirms after 2 completed weeks. Stage 1/3 boxes, a "Stage 2 · volume
  breakout" label (box break on ≥1.5× 10-wk volume) and Mansfield RS vs NIFTY are drawn
  with it. Module: `tools/stage_analysis.js` (bead Trading_Bramha-90g).
- **Unmeasured.** This is context, not a signal. The breakout label's test is bead
  Trading_Bramha-4mh, to be pre-registered before it is used.
- The daily Minervini template (`scan_stage2_uptrend`) is a different, daily definition.
  B-35 found it shares its hits with Momentum Continuation.
```

Prepend to `trading-wiki/wiki/log.md`, after its header comment, the entry
`## [2026-12-11] build | Weekly Weinstein stage indicator on the Chart Tool (90g)`, with
one bullet pointing to [[concepts/Stage-Analysis]].

- [ ] **Step 9: Commit**

```bash
git add tools/chart_dashboard.html trading-wiki/wiki/concepts/Stage-Analysis.md trading-wiki/wiki/log.md
git commit -m "feat(chart): weekly Weinstein stage indicator on 1W, card + tooltip (Trading_Bramha-90g)"
```

(Add `tools/sw.js` to the `git add` too if Step 6 changed it.)

---

## Spec coverage

| Spec requirement | Task |
|---|---|
| Rules 1–7, defaults, warm-up, no look-ahead | 1 |
| Completed weeks (IST), provisional week | 1 (compute), 3 (`stageTodayIST`, card) |
| First stage undetermined, no marker, faded band | 1, 3 |
| "(no base)" jumps; breakout only with a real Stage 1 box | 1 |
| Option clamping | 1 (chart passes defaults; **settings UI cut**, see Global Constraints) |
| Mansfield RS null before the bench's first print | 1, 2 |
| Shared cached benchmark, RS identical | 2 |
| `1w` only, greyed row, "Weekly only" card, redraw on return | 3 |
| SMA coloured by slope, bands, markers, boxes | 3 |
| Muted markers, "unmeasured" tooltip | 3 |
| Panel and footer | 3 (**desk card**, not a bottom-right box; see Global Constraints) |
| Service worker check | 3, step 6 |
| Tests 1–13 | 1, plus browser checks in 2 and 3 |
| Out of scope: no scanner, vote or Python port; breakout pre-registration | not built; bead 4mh |

## Stress Test Results: implementation plan

Bead Trading_Bramha-55n, 2026-12-12.

### Resolved Decisions
- **Band drawing order:** the histogram paints over the candles (Lightweight Charts draws
  in add order). Alpha is lowered to 0.08 (0.04 when faded) and checked on both themes.
- **Refactor coverage:** the identical-RS check now covers six cases (RELIANCE, JAYNECOIND
  with gaps, the crypto `BTC` path; each on 1d and 1w).
- **Tooltip trigger:** it fires on the whole change-week column, because v4 has no marker
  hit-testing. Accepted.
- **Security:** no new surface. An `/nope.js` → 404 check confirms the module allow-list.

### Changes Made
- Task 2: six before/after pairs. Task 3: band alpha, both-theme screenshots, 404 check.

### Deferred / Parking Lot
- A settings UI for indicator parameters (approved cut).

### Confidence Assessment
- Overall: **High**.
- Area of concern: the `fetchRsData` refactor, now guarded by six identical-output
  checks.

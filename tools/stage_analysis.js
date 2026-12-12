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
  // (Monday, or Sunday-evening UTC for an IST Monday open). start + 6 days lands on
  // Saturday for a Sunday-UTC stamp and on Sunday for a Monday stamp: both on or after
  // the week's last session, so conservative, never early.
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
        if (undetermined[i]) last.guessed = true;
      } else {
        boxes.push({ stage: s, startIdx: i, endIdx: i, startTime: bars[i].time, endTime: bars[i].time,
                     high: bars[i].high, low: bars[i].low, guessed: !!undetermined[i] });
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
        const box = boxes.find(b => b.stage === 1 && !b.guessed && b.endIdx === c.idx - 1);   // a real base: no guessed bars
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

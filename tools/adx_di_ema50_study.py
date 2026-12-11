"""Does "ADX > 20 rising + DI cross + EMA 50" predict returns?

Design fixed first in
trading-wiki/wiki/analyses/ADX-DI-EMA50-Cross-Pre-Registration.md.

    py -3 tools/adx_di_ema50_study.py          # both panels, prints and saves JSON
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import backtest as bt
import scanner_templates as sc
from cache_paths import CACHE_ROOT

HERE = Path(__file__).resolve().parent
PREREG = HERE.parent / "trading-wiki/wiki/analyses/ADX-DI-EMA50-Cross-Pre-Registration.md"
HORIZONS, DECIDE = (5, 10, 20, 60), 20
WINDOW, WARMUP, MIN_TURNOVER, MAX_MOVE = 10, 100, 5e7, 0.50
MIN_EVENTS, MIN_DATES, ALPHA = 300, 100, 0.05
ROT_GAP, ROT_STEP = 60, 3
SPLIT = pd.Timestamp("2020-10-01")


def events(df: pd.DataFrame, side: str, *, adx_min: float | None = 20.0,
           ema: bool = True, window: int = WINDOW) -> np.ndarray:
    """Boolean per bar: first bar after a DI cross where every condition holds."""
    p, m, a = (x.to_numpy(float) for x in sc._adx_di_series(df))
    c = df["close"].to_numpy(float)
    e = df["close"].ewm(span=50, adjust=False).mean().to_numpy()
    if side == "bear":
        p, m, c, e = m, p, -c, -e
    lead = p > m
    cross = np.r_[False, lead[1:] & (p[:-1] <= m[:-1])]
    ok = lead.copy()
    if adx_min is not None:
        ok &= (a > adx_min) & np.r_[False, a[1:] > a[:-1]]
    if ema:
        ok &= c > e
    out = np.zeros(len(df), bool)
    for i in np.flatnonzero(cross):
        for j in range(i, min(i + window + 1, len(df))):
            if not lead[j]:
                break
            if ok[j]:
                out[j] = True
                break
    out[:WARMUP] = False
    return out


VARIANTS = {
    "setup": {},
    "cross only": {"adx_min": None, "ema": False, "window": 0},
    "cross + ADX, no EMA 50": {"ema": False},
    "all on one bar": {"window": 0},
    "ADX above 25": {"adx_min": 25.0},
}


class Panel:
    """Dates x symbols. `excess[h]` is the stock's forward return minus the mean
    of every eligible stock that day."""

    def __init__(self, frames: dict[str, pd.DataFrame]):
        self.frames = frames
        self.syms = list(frames)
        wide = {k: pd.DataFrame({s: f[k] for s, f in frames.items()}).sort_index()
                for k in ("open", "close")}
        n = wide["close"].notna().sum(axis=1)
        # Half-empty sessions (stray dates from one name) are not market days.
        days = n.index[n >= 0.5 * n.rolling(21, center=True, min_periods=1).median()]
        op, cl = (wide[k].loc[days] for k in ("open", "close"))
        self.days = days
        turn = pd.DataFrame({s: (f["close"] * f["volume"]).rolling(20).median()
                             for s, f in frames.items()}).reindex(days)
        bars = pd.DataFrame({s: pd.Series(np.arange(len(f)), f.index)
                             for s, f in frames.items()}).reindex(days)
        self.ok = ((turn >= MIN_TURNOVER) & (bars >= WARMUP)).to_numpy()
        bad = (cl.pct_change(fill_method=None).abs() > MAX_MOVE).cumsum()
        self.excess = {}
        for h in HORIZONS:
            fwd = op.shift(-1 - h) / op.shift(-1) - 1.0
            clean = bad.shift(-1 - h) == bad
            r = fwd.where(clean).to_numpy(float, copy=True)
            r[~self.ok] = np.nan
            k = np.isfinite(r).sum(axis=1)
            mean = np.where(k >= 20, np.nansum(r, axis=1) / np.maximum(k, 1), np.nan)
            self.excess[h] = r - mean[:, None]

    def mask(self, side: str, **kw) -> np.ndarray:
        m = pd.DataFrame({s: pd.Series(events(f, side, **kw), f.index)
                          for s, f in self.frames.items()}).reindex(self.days)
        return m.fillna(False).to_numpy(bool) & self.ok


def date_mean(ex: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> tuple[float, int, int]:
    """(mean over dates of the day's mean excess, events, dates)."""
    v = ex[rows, cols]
    good = np.isfinite(v)
    if not good.any():
        return float("nan"), 0, 0
    cnt = np.bincount(rows[good], minlength=len(ex))
    tot = np.bincount(rows[good], weights=v[good], minlength=len(ex))
    hit = cnt > 0
    return float((tot[hit] / cnt[hit]).mean()), int(good.sum()), int(hit.sum())


def rotation_p(ex: np.ndarray, mask: np.ndarray) -> tuple[float, float, int]:
    """(two-sided p, mean of the shifted results, number of shifts)."""
    live = np.flatnonzero(np.isfinite(ex).any(axis=1))
    ex, mask = ex[live], mask[live]
    rows, cols = np.nonzero(mask)
    n = len(ex)
    obs = date_mean(ex, rows, cols)[0]
    null = np.array([date_mean(ex, (rows + k) % n, cols)[0]
                     for k in range(ROT_GAP, n - ROT_GAP + 1, ROT_STEP)])
    null = null[np.isfinite(null)]
    c = null.mean()
    p = (1 + (np.abs(null - c) >= abs(obs - c)).sum()) / (1 + len(null))
    return float(p), float(c), len(null)


def measure(panel: Panel, side: str, **kw) -> dict:
    m = panel.mask(side, **kw)
    rows, cols = np.nonzero(m)
    out: dict = {}
    for h in HORIZONS:
        mean, n, d = date_mean(panel.excess[h], rows, cols)
        out[f"h{h}"] = {"excess_pct": round(mean * 100, 3), "events": n, "dates": d}
    v = panel.excess[DECIDE][rows, cols]
    v = v[np.isfinite(v)]
    out["beat_rate_pct"] = round(float((v > 0).mean() * 100), 1) if len(v) else None
    ex = panel.excess[DECIDE][np.isfinite(panel.excess[DECIDE])]
    out["base_beat_rate_pct"] = round(float((ex > 0).mean() * 100), 1)
    out["p_rot"], c, out["shifts"] = rotation_p(panel.excess[DECIDE], m)
    out["rotation_mean_pct"] = round(c * 100, 3)
    return out


def holm(ps: list[float]) -> list[float]:
    order, out, run = np.argsort(ps), [0.0] * len(ps), 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, ps[i] * (len(ps) - k)))
        out[i] = run
    return out


def verdict(side: str, main: dict, check: dict | None, p_holm: float, cost: float) -> str:
    d = main[f"h{DECIDE}"]
    if d["events"] < MIN_EVENTS or d["dates"] < MIN_DATES:
        return "TOO FEW"
    if p_holm >= ALPHA:
        return "NO EDGE"
    sign = 1 if side == "bull" else -1
    toll = cost if side == "bull" else 0.0
    if d["excess_pct"] * sign < 0:
        return "BACKFIRES"
    good = d["excess_pct"] * sign - toll > 0
    rep = check is not None and check[f"h{DECIDE}"]["excess_pct"] * sign - toll > 0
    return "WORKS" if good and rep else "NO EDGE"


def _clean(f: pd.DataFrame) -> pd.DataFrame:
    f = f[["open", "high", "low", "close", "volume"]].astype(float).dropna()
    f = f[(f[["open", "high", "low", "close"]] > 0).all(axis=1)]
    return f[~f.index.duplicated()].sort_index()


def load_main() -> dict[str, pd.DataFrame]:
    raw = pd.read_pickle(CACHE_ROOT / "sweep_reconcile_frames.pkl")
    out = {s: _clean(f) for s, f in raw.items() if f is not None}
    return {s: f for s, f in out.items() if len(f) > WARMUP + 80}


def load_check() -> dict[str, pd.DataFrame]:
    out = {}
    for p in sorted((CACHE_ROOT / "cardinality_deep").glob("*_1d.json")):
        bars = json.loads(p.read_text()).get("bars") or []
        if not bars:
            continue
        f = pd.DataFrame(bars)
        f.index = pd.to_datetime(f["time"], unit="s").dt.normalize()
        f = _clean(f)
        f = f[f.index < SPLIT]
        if len(f) > WARMUP + 80:
            out[p.name[:-8]] = f
    return out


def run() -> dict:
    cost = bt.COST_INDIAN.round_trip_pct(500, 500)
    res: dict = {"prereg_sha256": hashlib.sha256(PREREG.read_bytes()).hexdigest(),
                 "cost_pct": round(cost, 3)}
    for name, load in (("main", load_main), ("check", load_check)):
        panel = Panel(load())
        res[name] = {"stocks": len(panel.syms), "from": str(panel.days[0].date()),
                     "to": str(panel.days[-1].date()),
                     **{side: {v: measure(panel, side, **kw) for v, kw in VARIANTS.items()}
                        for side in ("bull", "bear")}}
    sides = ("bull", "bear")
    ph = holm([res["main"][s]["setup"]["p_rot"] for s in sides])
    res["verdict"] = {s: {"p_holm": round(p, 4),
                          "verdict": verdict(s, res["main"][s]["setup"],
                                             res["check"][s]["setup"], p, cost)}
                      for s, p in zip(sides, ph)}
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    (CACHE_ROOT / "adx_di_ema50_study.json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1))

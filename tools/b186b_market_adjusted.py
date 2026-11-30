"""b186b_market_adjusted.py — B-186b: market-adjusted re-test of gap_up and abcd edges.

Pre-registered in trading-wiki/wiki/analyses/B-186b-Market-Adjusted-Gap-ABCD.md
before any real-data run. No real-data run has been made at the time of this commit.

Measures `gap_up` and `abcd` with:
  * market-adjusted excess = stock forward log return − NIFTY forward log return
  * date-clustered standard errors (decision statistic at the 20-session horizon)
  * circuit-locked exclusion (gap_up)
  * earnings-matched control (gap_up)

Reuses `tour_base_rates.detector_events` for point-in-time event detection so the
event set is identical to B-186; only the statistic changes.

Run (Python 3.14, which has pandas/numpy/scipy/yfinance + network):
    C:\\Users\\Owner\\AppData\\Local\\Programs\\Python\\Python314\\python.exe -X utf8 tools/b186b_market_adjusted.py --panel 300
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cache_paths
import chart_tour as ct
import crt_sweep_overlap as ov
import nse_universe as nu
import tour_base_rates as tbr

HORIZONS = (5, 20, 60)
EVAL_BARS = ov.EVAL_BARS          # 750 — same panel span as B-186
WARMUP = tbr.WARMUP               # 35
MIN_SYMBOLS, MIN_EVENTS = 30, 100
ALPHA = 0.05
CACHE_ROOT = cache_paths.CACHE_ROOT
OUT = CACHE_ROOT / "b186b_market_adjusted.json"

DETECTOR_KEYS = ["gap_up", "abcd"]
DETECTORS = {k: ct.DETECTORS[k] for k in DETECTOR_KEYS}

_NIFTY = None  # (nifty_dates: DatetimeIndex, nifty_close: ndarray) — set by Pool initializer


# --------------------------------------------------------------------------- #
# NIFTY + workers
# --------------------------------------------------------------------------- #

def _init(nifty_dates, nifty_close):
    global _NIFTY
    _NIFTY = (nifty_dates, nifty_close)


def _load_nifty():
    """Download ^NSEI daily, return (session-date index, close array)."""
    nfty = yf.download("^NSEI", period="max", interval="1d", progress=False, auto_adjust=True)
    if nfty is None or nfty.empty:
        raise SystemExit("[fatal] ^NSEI download returned nothing")
    if isinstance(nfty.columns, pd.MultiIndex):
        nfty.columns = [c[0].lower() for c in nfty.columns]
    else:
        nfty.columns = [c.lower() for c in nfty.columns]
    # index is tz-aware IST; extract the session date in that tz -> tz-naive dates
    nifty_dates = pd.DatetimeIndex(nfty.index.date)
    nifty_close = nfty["close"].to_numpy(float)
    return nifty_dates, nifty_close


def _fetch(sym):
    raw = ov._fetch(sym)  # screener_pipeline.fetch_ohlcv(sym, days=1500) -> yfinance {sym}.NS
    if raw is None or len(raw) < EVAL_BARS + 60:
        return None
    df = raw.rename(columns=str.lower).copy()
    df.index = pd.to_datetime(df.pop("date"))  # tz-naive session dates
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def _worker(sym):
    """Detect events for one symbol and attach market-adjusted forward excess."""
    df = _fetch(sym)
    if df is None:
        return []
    start = len(df) - EVAL_BARS
    events = tbr.detector_events(df, DETECTORS, max(0, start - WARMUP))
    nifty_dates, nifty_close = _NIFTY
    c = df["close"].to_numpy(float)
    o = df["open"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    rows = []
    for e in events:
        i = int(e["bar"])
        if i < 1:
            continue
        ev_date = df.index[i]
        # --- circuit-locked exclusion (gap_up only) -----------------------
        circuit_locked = False
        if e["key"] == "gap_up":
            gap = o[i] / c[i - 1] - 1.0
            hi, lo, cl = float(h[i]), float(l[i]), float(c[i])
            pc = float(c[i - 1])
            if gap >= 0.03 and pc > 0 and cl >= hi * 0.9999 and (hi - lo) / pc < 0.01:
                circuit_locked = True
        # --- market-adjusted forward excess vs NIFTY ----------------------
        excess = {}
        nifty_t = int(nifty_dates.searchsorted(ev_date, side="left"))
        nifty_ok = 0 <= nifty_t < len(nifty_close)
        for hh in HORIZONS:
            if i + hh >= len(c):
                excess[hh] = np.nan
                continue
            stock_ret = math.log(c[i + hh] / c[i])
            if not nifty_ok or nifty_t + hh >= len(nifty_close):
                mkt_ret = np.nan
            else:
                mkt_ret = math.log(float(nifty_close[nifty_t + hh]) / float(nifty_close[nifty_t]))
            excess[hh] = stock_ret - mkt_ret
        rows.append({
            "sym": sym, "key": e["key"], "date": str(ev_date.date()),
            "bar": i, "tone": e["tone"],
            "circuit_locked": bool(circuit_locked),
            "x5": float(excess[5]) if np.isfinite(excess[5]) else None,
            "x20": float(excess[20]) if np.isfinite(excess[20]) else None,
            "x60": float(excess[60]) if np.isfinite(excess[60]) else None,
        })
    return rows


# --------------------------------------------------------------------------- #
# Earnings cache
# --------------------------------------------------------------------------- #

def _load_earnings():
    """{symbol: [earning dates]} from the earnings cache (local, fast)."""
    ed = CACHE_ROOT / "earnings"
    out = {}
    if not ed.exists():
        return out
    for f in ed.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            sym = str(d.get("symbol", f.stem)).upper()
            dates = []
            for ev in d.get("events", []):
                dt = ev.get("date")
                if dt:
                    dates.append(pd.Timestamp(dt).date())
            out[sym] = dates
        except Exception:
            pass
    return out


def _near_earnings(sym, ev_date_str, earnings, days=3):
    ev_dates = earnings.get(sym.upper())
    if not ev_dates:
        return None  # no earnings data for this symbol
    ed = pd.Timestamp(ev_date_str).date()
    return any(abs((ev_dt - ed).days) <= days for ev_dt in ev_dates)


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #

def _t_test(values):
    """One-sample t-test against 0. Returns (mean, p, n) or (None, None, n)."""
    v = np.array([x for x in values if x is not None], dtype=float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return None, None, len(v)
    return float(v.mean()), float(stats.ttest_1samp(v, 0.0).pvalue), len(v)


def holm_adjust(pvals):
    """Holm step-down adjusted p-values, aligned with input order (None -> None)."""
    present = [(i, p) for i, p in enumerate(pvals) if p is not None]
    out = [None] * len(pvals)
    if not present:
        return out
    idxs, ps = zip(*present)
    ps = np.array(ps, dtype=float)
    m = len(ps)
    order = np.argsort(ps)
    adj = np.maximum.accumulate((m - np.arange(m)) * ps[order])
    resolved = [None] * m
    for j, oi in enumerate(order):
        resolved[oi] = min(float(adj[j]), 1.0)
    for i, oi in enumerate(idxs):
        out[oi] = resolved[i]
    return out


def _label(n_symbols, n_events, holm_p, mean20):
    if n_symbols < MIN_SYMBOLS or n_events < MIN_EVENTS or holm_p is None or mean20 is None:
        return "TOO_FEW"
    if holm_p < ALPHA and mean20 > 0:
        return "EDGE"
    if holm_p < ALPHA and mean20 < 0:
        return "INVERTED"
    return "ORDINARY"


def aggregate(events, key):
    d = [e for e in events if e["key"] == key]
    n_events = len(d)
    if n_events == 0:
        return {
            "key": key, "n_events": 0, "n_symbols": 0, "n_dates": 0,
            "mean5": None, "mean20": None, "mean60": None,
            "ps_mean20": None, "ps_p20": None, "dc_p20": None,
            "circuit_dropped": 0,
        }
    df = pd.DataFrame(d)
    n_symbols = int(df["sym"].nunique())
    n_dates = int(df["date"].nunique())
    circuit_dropped = int(df["circuit_locked"].sum())

    ps = df.groupby("sym")["x20"].mean()
    ps_mean20, ps_p20, _ = _t_test(ps.values)

    per_date = df.groupby("date")["x20"].mean()
    dc_mean20, dc_p20, _ = _t_test(per_date.values)

    mean5 = float(df["x5"].mean()) if df["x5"].notna().any() else None
    mean60 = float(df["x60"].mean()) if df["x60"].notna().any() else None

    return {
        "key": key, "n_events": n_events, "n_symbols": n_symbols, "n_dates": n_dates,
        "mean5": mean5, "mean20": float(dc_mean20) if dc_mean20 is not None else None,
        "mean60": mean60,
        "ps_mean20": float(ps_mean20) if ps_mean20 is not None else None,
        "ps_p20": ps_p20,
        "dc_p20": dc_p20,
        "dc_t": None,  # filled below
        "circuit_dropped": circuit_dropped,
    }


def _t_stat(values):
    v = np.array([x for x in values if x is not None], dtype=float)
    v = v[np.isfinite(v)]
    if len(v) < 2 or np.std(v, ddof=1) == 0:
        return None
    return float(v.mean() / (np.std(v, ddof=1) / math.sqrt(len(v))))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main(argv=None):
    ap = argparse.ArgumentParser(description="B-186b: market-adjusted re-test of gap_up and abcd")
    ap.add_argument("--panel", type=int, default=300,
                    help="panel size from nifty500[:panel] (default 300, the B-186 main panel)")
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    a = ap.parse_args(argv)

    syms = nu.symbols("nifty500")[: a.panel]
    print(f"panel: nifty500[:{a.panel}] = {len(syms)} names, last {EVAL_BARS} bars each")
    nifty_dates, nifty_close = _load_nifty()
    print(f"NIFTY (^NSEI): {len(nifty_close)} bars, {nifty_dates[0].date()} -> {nifty_dates[-1].date()}")
    earnings = _load_earnings()
    print(f"earnings cache: {len(earnings)} symbols with data")

    all_rows = []
    if a.workers > 1:
        with Pool(a.workers, initializer=_init, initargs=(nifty_dates, nifty_close)) as pool:
            for k, part in enumerate(pool.imap_unordered(_worker, syms, chunksize=2), 1):
                all_rows += part
                if k % 25 == 0:
                    print(f"  {k}/{len(syms)} symbols, {len(all_rows)} events", flush=True)
    else:
        _init(nifty_dates, nifty_close)
        for s in syms:
            all_rows += _worker(s)

    print(f"total events: {len(all_rows)}")

    # --- aggregate per detector -------------------------------------------
    agg = {k: aggregate(all_rows, k) for k in DETECTOR_KEYS}
    holm = holm_adjust([agg[k]["dc_p20"] for k in DETECTOR_KEYS])
    for i, k in enumerate(DETECTOR_KEYS):
        agg[k]["dc_p20_holm"] = holm[i]
        dc_vals = [e["x20"] for e in all_rows if e["key"] == k and e["x20"] is not None]
        per_date = pd.DataFrame([{"date": e["date"], "x20": e["x20"]} for e in all_rows
                                 if e["key"] == k and e["x20"] is not None]).groupby("date")["x20"].mean()
        agg[k]["dc_t"] = _t_stat(per_date.values)
        agg[k]["label"] = _label(agg[k]["n_symbols"], agg[k]["n_events"], holm[i],
                                 agg[k]["mean20"])

    # --- earnings-matched control (gap_up only) ---------------------------
    gap_rows = [e for e in all_rows if e["key"] == "gap_up"]
    near, not_near, no_data = [], [], []
    for e in gap_rows:
        ne = _near_earnings(e["sym"], e["date"], earnings)
        if ne is None:
            no_data.append(e)
        elif ne:
            near.append(e)
        else:
            not_near.append(e)

    def _split_stats(rows):
        xs = [e["x20"] for e in rows if e["x20"] is not None]
        mean, p, n = _t_test(xs)
        return {"n": len(rows), "n_with_x": n, "mean20": mean, "p20": p}

    earnings_split = {
        "near_earnings": _split_stats(near),
        "not_near_earnings": _split_stats(not_near),
        "no_earnings_data": len(no_data),
    }

    for k in DETECTOR_KEYS:
        a_ = agg[k]
        m20 = "" if a_["mean20"] is None else f"{a_['mean20']*100:+.2f}%"
        dct = "" if a_["dc_t"] is None else f"{a_['dc_t']:+.3f}"
        ps_m = "" if a_["ps_mean20"] is None else f"{a_['ps_mean20']*100:+.2f}%"
        print(f"\n{k:10s} label={a_['label']:9s} n_events={a_['n_events']:6d} "
              f"n_symbols={a_['n_symbols']:4d} n_dates={a_['n_dates']:5d}")
        print(f"   mean20(mkt-adj)={m20}  dc_t={dct}"
              f"  dc_p={a_['dc_p20']}  dc_p_holm={a_['dc_p20_holm']}")
        print(f"   per-symbol mean20={ps_m}  ps_p20={a_['ps_p20']}")
        if k == "gap_up":
            print(f"   circuit_locked dropped={a_['circuit_dropped']}")
            en = earnings_split["near_earnings"]; nn = earnings_split["not_near_earnings"]
            en_s = "" if en["mean20"] is None else f"{en['mean20']*100:+.2f}% (n={en['n']})"
            nn_s = "" if nn["mean20"] is None else f"{nn['mean20']*100:+.2f}% (n={nn['n']})"
            print(f"   earnings: near={en_s} | not-near={nn_s} | no-data={earnings_split['no_earnings_data']}")

    payload = {
        "asOf": date.today().isoformat(),
        "panel": f"nifty500[:{a.panel}], last {EVAL_BARS} daily bars, crt_sweep_overlap._fetch",
        "horizons": list(HORIZONS),
        "decides": 20,
        "method": "market-adjusted excess (stock fwd log return − NIFTY fwd log return); "
                  "date-clustered t-test at 20d decides; Holm across gap_up + abcd; "
                  "circuit-locked exclusion + earnings control for gap_up",
        "detectors": agg,
        "earnings_split_gap_up": earnings_split,
        "nifty_bars": len(nifty_close),
        "earnings_symbols_cached": len(earnings),
    }
    def _write(payload, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, path)
    _write(payload, OUT)
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()

#!/usr/bin/env python3
"""htf_fvg_ltf_mss_study.py — bead upg: does a 1h MSS inside a daily FVG beat the parts?

Pre-registered in trading-wiki/wiki/analyses/HTF-FVG-LTF-MSS-Pre-Registration.md
(commit d12cc35) before this file existed. Every constant below is copied from that page.

    py -3 -X utf8 tools/htf_fvg_ltf_mss_study.py --fetch      # one-time 1h panel fetch
    py -3 -X utf8 tools/htf_fvg_ltf_mss_study.py --procs 7    # run

Arms: T = gap tap then MSS in the gap's direction; B1 = the same MSS outside any live gap,
matched 1:1; B2 = gap tap with no MSS. Symbol is the unit; Holm over T-B1 and T-B2 @5.
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from cache_paths import CACHE_ROOT

# ── fixed by the pre-registration ────────────────────────────────────────────
MIN_GAP_PCT = 0.25
GAP_LIFE = 120          # sessions
PIVOT = 3
WATCH = 14              # 1h bars after the tap
WATCH_15M = 56
HORIZONS = (1, 5, 10)   # NSE sessions after entry
PRIMARY = 5
COST = 0.001            # round trip
ATR_LEN = 14
STOP_ATR = 0.1
TARGET_R = 2.0
TIME_STOP = 10          # sessions
MIN_SESSIONS = 300
FLOOR_SYMBOLS, FLOOR_T, FLOOR_PAIRS = 40, 150, 100
NO_OVERLAP_BARS = 35    # ~5 sessions of 1h bars between a T and its B1 entry


def _main_checkout_db() -> Path:
    """The panel lives in the main checkout's store so it outlives a worktree."""
    here = Path(__file__).resolve().parent
    parts = here.parts
    if ".claude" in parts:
        root = Path(*parts[:parts.index(".claude")])
        return root / "tools" / "intraday.db"
    return here / "intraday.db"


DB = _main_checkout_db()
OUT = CACHE_ROOT / "htf_fvg_ltf_mss_study.json"
PANEL = CACHE_ROOT / "htf_fvg_ltf_mss_panel.json"


# ── detectors (pure, tested) ─────────────────────────────────────────────────
def find_gaps(dh: np.ndarray, dl: np.ndarray) -> list[dict]:
    """Three-candle FVGs as in tools/fvg.js findZones. `i` is the right candle."""
    out = []
    for i in range(2, len(dh)):
        if dl[i] > dh[i - 2]:
            top, bot, bull = dl[i], dh[i - 2], True
        elif dh[i] < dl[i - 2]:
            top, bot, bull = dl[i - 2], dh[i], False
        else:
            continue
        if (top - bot) / bot * 100 >= MIN_GAP_PCT:
            out.append({"i": i, "bull": bull, "top": float(top), "bot": float(bot)})
    return out


def gap_death(g: dict, dc: np.ndarray) -> int:
    """Index of the last daily session the gap is live (death day inclusive)."""
    end = min(len(dc) - 1, g["i"] + GAP_LIFE)
    for d in range(g["i"] + 1, end + 1):
        if (g["bull"] and dc[d] < g["bot"]) or (not g["bull"] and dc[d] > g["top"]):
            return d
    return end


def pivot_highs(h: np.ndarray, p: int = PIVOT) -> np.ndarray:
    """Bool mask: bar q is a pivot high (max of q-p..q+p). Known only at q+p."""
    m = np.zeros(len(h), bool)
    for q in range(p, len(h) - p):
        m[q] = h[q] == h[q - p:q + p + 1].max()
    return m


def pivot_lows(l: np.ndarray, p: int = PIVOT) -> np.ndarray:
    m = np.zeros(len(l), bool)
    for q in range(p, len(l) - p):
        m[q] = l[q] == l[q - p:q + p + 1].min()
    return m


def mss_after_tap(t: int, bull: bool, h, l, c, ph, pl, bot, top,
                  watch: int = WATCH, last_bar: int | None = None,
                  p: int = PIVOT) -> int | None:
    """First bar in t+1..t+watch closing beyond the latest pivot formed at or before
    the tap and confirmed by the previous bar. Cancelled by a close beyond the gap's
    far edge (tap bar included) or by the gap dying (bars past `last_bar`)."""
    n = len(c)
    stop = min(n - 1, t + watch)
    if last_bar is not None:
        stop = min(stop, last_bar)
    for i in range(t, stop + 1):
        if (bull and c[i] < bot) or (not bull and c[i] > top):
            return None
        if i == t:
            continue
        lvl = None
        for q in range(min(t, i - 1 - p), p - 1, -1):
            if (ph if bull else pl)[q]:
                lvl = h[q] if bull else l[q]
                break
        if lvl is not None and ((bull and c[i] > lvl) or (not bull and c[i] < lvl)):
            return i
    return None


def all_mss(h, l, c, ph, pl, p: int = PIVOT) -> list[tuple[int, bool]]:
    """Every first close beyond a confirmed pivot (the MSS rule with no tap anchor)."""
    out = []
    last_hi = last_lo = None
    used_hi = used_lo = True
    for i in range(1, len(c)):
        q = i - 1 - p
        if q >= p:
            if ph[q]:
                last_hi, used_hi = h[q], False
            if pl[q]:
                last_lo, used_lo = l[q], False
        if last_hi is not None and not used_hi and c[i] > last_hi:
            out.append((i, True))
            used_hi = True
        if last_lo is not None and not used_lo and c[i] < last_lo:
            out.append((i, False))
            used_lo = True
    return out


def atr(h, l, c, n: int = ATR_LEN) -> np.ndarray:
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return pd.Series(tr).rolling(n, min_periods=1).mean().to_numpy()


def fwd_return(e: int, bull: bool, o, c, sess_of_bar, sess_last_bar, k: int) -> float | None:
    """Net log return from bar e's open to the close of the k-th session after entry."""
    s = sess_of_bar[e] + k
    if s >= len(sess_last_bar):
        return None
    r = math.log(c[sess_last_bar[s]] / o[e])
    return (r if bull else -r) - COST


def plan_r(e: int, bull: bool, stop: float, o, h, l, c, sess_of_bar, sess_last_bar) -> float | None:
    entry = o[e]
    risk = (entry - stop) if bull else (stop - entry)
    if risk <= 0:
        return None
    s = sess_of_bar[e] + TIME_STOP
    if s >= len(sess_last_bar):
        return None
    end = sess_last_bar[s]
    tgt = entry + TARGET_R * risk if bull else entry - TARGET_R * risk
    cost_r = COST * entry / risk
    for i in range(e, end + 1):
        if (bull and l[i] <= stop) or (not bull and h[i] >= stop):
            return -1.0 - cost_r
        if (bull and h[i] >= tgt) or (not bull and l[i] <= tgt):
            return TARGET_R - cost_r
    return ((c[end] - entry) if bull else (entry - c[end])) / risk - cost_r


# ── per-symbol event extraction ──────────────────────────────────────────────
def load_ltf(sym: str, interval: str, db: Path = DB) -> pd.DataFrame | None:
    with sqlite3.connect(db) as con:
        df = pd.read_sql_query(
            "select ts, open, high, low, close from bars where symbol=? and interval=? "
            "order by ts", con, params=(sym, interval))
    if df.empty:
        return None
    df = df.dropna().reset_index(drop=True)
    df["session"] = df["ts"].str[:10]          # IST date: ts is stored with +05:30
    return df


def events(ltf: pd.DataFrame, daily: pd.DataFrame, watch: int = WATCH,
           placebo: bool = False) -> dict:
    o, h, l, c = (ltf[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    sessions = sorted(ltf["session"].unique())
    sidx = {s: k for k, s in enumerate(sessions)}
    sess_of_bar = ltf["session"].map(sidx).to_numpy()
    sess_last_bar = ltf.groupby("session").tail(1).index.to_numpy()
    sess_first_bar = ltf.groupby("session").head(1).index.to_numpy()
    ph, pl = pivot_highs(h), pivot_lows(l)
    a = atr(h, l, c)

    ddates = daily["date"].dt.strftime("%Y-%m-%d").to_numpy()
    dh, dl, dc = (daily[k].to_numpy(float) for k in ("high", "low", "close"))
    first_ltf = sessions[0]

    T, B2, live_bands = [], [], []
    for g in find_gaps(dh, dl):
        if placebo:
            ht = g["top"] - g["bot"]
            sh = -ht if g["bull"] else ht
            g = {**g, "top": g["top"] + sh, "bot": g["bot"] + sh}
        dead = gap_death(g, dc)
        if g["i"] + 1 >= len(ddates):
            continue
        live_from, live_to = ddates[g["i"] + 1], ddates[dead]
        if live_to < first_ltf:
            continue
        # already tapped on a daily bar before the 1h span starts -> cannot arm
        pre = [d for d in range(g["i"] + 1, dead + 1) if ddates[d] < first_ltf]
        if any(dh[d] >= g["bot"] and dl[d] <= g["top"] for d in pre):
            continue
        cand = [s for s in sessions if live_from <= s <= live_to]
        if not cand:
            continue
        b0, b1 = sess_first_bar[sidx[cand[0]]], sess_last_bar[sidx[cand[-1]]]
        live_bands.append((b0, b1, g["bull"], g["bot"], g["top"]))
        hit = np.nonzero((h[b0:b1 + 1] >= g["bot"]) & (l[b0:b1 + 1] <= g["top"]))[0]
        if not len(hit):
            continue
        t = b0 + int(hit[0])
        m = mss_after_tap(t, g["bull"], h, l, c, ph, pl, g["bot"], g["top"],
                          watch=watch, last_bar=b1)
        age = (sidx[ltf["session"].iat[t]] - sidx[live_from] + 1) if live_from in sidx else None
        base = {"bull": g["bull"], "size": (g["top"] - g["bot"]) / g["bot"] * 100, "age": age}
        if m is not None and m + 1 < len(c):
            e = m + 1
            stop = (l[t:m + 1].min() - STOP_ATR * a[m]) if g["bull"] else \
                   (h[t:m + 1].max() + STOP_ATR * a[m])
            T.append({**base, "e": e, "session": ltf["session"].iat[e],
                      **{f"r{k}": fwd_return(e, g["bull"], o, c, sess_of_bar, sess_last_bar, k)
                         for k in HORIZONS},
                      "R": plan_r(e, g["bull"], stop, o, h, l, c, sess_of_bar, sess_last_bar)})
        elif m is None and t + watch + 1 < len(c):
            e = t + watch + 1
            B2.append({**base, "e": e, "session": ltf["session"].iat[e],
                       **{f"r{k}": fwd_return(e, g["bull"], o, c, sess_of_bar, sess_last_bar, k)
                          for k in HORIZONS}})

    B1 = []
    if not placebo:
        for i, bull in all_mss(h, l, c, ph, pl):
            if i + 1 >= len(c):
                continue
            lo = max(0, i - watch)
            hmax, lmin = h[lo:i + 1].max(), l[lo:i + 1].min()
            if any(b0 <= i <= b1 and gb == bull and hmax >= bot and lmin <= top
                   for b0, b1, gb, bot, top in live_bands):
                continue
            e = i + 1
            B1.append({"bull": bull, "e": e, "session": ltf["session"].iat[e],
                       **{f"r{k}": fwd_return(e, bull, o, c, sess_of_bar, sess_last_bar, k)
                          for k in HORIZONS}})
    return {"T": T, "B1": B1, "B2": B2}


def _quarter(s: str) -> tuple[str, int]:
    return s[:4], (int(s[5:7]) - 1) // 3


def match_b1(T: list[dict], B1: list[dict]) -> list[tuple[dict, dict]]:
    """1:1 nearest B1 of same direction and calendar quarter, no reuse, no overlap."""
    used, pairs = set(), []
    for t in sorted(T, key=lambda x: x["e"]):
        best = None
        for j, b in enumerate(B1):
            if j in used or b["bull"] != t["bull"] or _quarter(b["session"]) != _quarter(t["session"]):
                continue
            d = abs(b["e"] - t["e"])
            if d <= NO_OVERLAP_BARS:
                continue
            if best is None or d < best[0]:
                best = (d, j)
        if best:
            used.add(best[1])
            pairs.append((t, B1[best[1]]))
    return pairs


# ── panel + workers ──────────────────────────────────────────────────────────
def panel_symbols() -> list[str]:
    import nse_universe as nu
    return nu.symbols("nifty500")[300:500]


def fetch_panel() -> dict:
    import intraday_store as ist
    ist.init_db(DB)
    syms, rows = panel_symbols(), []
    for k, s in enumerate(syms, 1):
        r = ist.fetch_and_store(f"{s}.NS", "1h", db_path=DB)
        rows.append({"symbol": s, "written": r["written"], "error": r["error"]})
        print(f"{k:3d}/{len(syms)} {s:12s} {r['written']:5d} {r['error'] or ''}", flush=True)
    frozen = {"frozen": date.today().isoformat(), "db": str(DB), "symbols": rows}
    PANEL.write_text(json.dumps(frozen, indent=2), encoding="utf-8")
    return frozen


def _daily(sym: str) -> pd.DataFrame | None:
    import crt_sweep_overlap as ov
    return ov._fetch(sym)


def worker(args) -> dict | None:
    sym, interval, watch, with_placebo = args
    ltf = load_ltf(f"{sym}.NS", interval)
    if ltf is None or ltf["session"].nunique() < (MIN_SESSIONS if interval == "1h" else 1):
        return {"symbol": sym, "dropped": True}
    daily = _daily(sym)
    if daily is None:
        return {"symbol": sym, "dropped": True}
    daily = daily[daily["date"].dt.strftime("%Y-%m-%d") <= ltf["session"].iat[-1]]
    daily = daily.reset_index(drop=True)
    ev = events(ltf, daily, watch=watch)
    res = {"symbol": sym, "dropped": False, "T": ev["T"], "B2": ev["B2"],
           "pairs": match_b1(ev["T"], ev["B1"]), "n_B1": len(ev["B1"])}
    if with_placebo:
        res["P"] = events(ltf, daily, watch=watch, placebo=True)["T"]
    return res


# ── statistics ───────────────────────────────────────────────────────────────
def ttest(xs) -> tuple[float, float, int]:
    a = np.asarray([x for x in xs if x is not None and not math.isnan(x)], float)
    if len(a) < 2 or a.std(ddof=1) == 0:
        return float("nan"), float("nan"), len(a)
    from scipy import stats
    t = a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))
    return float(a.mean()), float(2 * stats.t.sf(abs(t), len(a) - 1)), len(a)


def _m(xs):
    xs = [x for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None


def contrasts(rows: list[dict], k: int, lo: str | None = None, hi: str | None = None) -> dict:
    def inwin(s):
        return (lo is None or s >= lo) and (hi is None or s < hi)
    d1, d2 = [], []
    for r in rows:
        pr = [(t[f"r{k}"], b[f"r{k}"]) for t, b in r["pairs"]
              if inwin(t["session"]) and t[f"r{k}"] is not None and b[f"r{k}"] is not None]
        if pr:
            d1.append(float(np.mean([x - y for x, y in pr])))
        mt = _m([t[f"r{k}"] for t in r["T"] if inwin(t["session"])])
        mb = _m([b[f"r{k}"] for b in r["B2"] if inwin(b["session"])])
        if mt is not None and mb is not None:
            d2.append(mt - mb)
    m1, p1, n1 = ttest(d1)
    m2, p2, n2 = ttest(d2)
    return {"T_minus_B1": {"mean": m1, "p": p1, "n_symbols": n1},
            "T_minus_B2": {"mean": m2, "p": p2, "n_symbols": n2}}


def holm(ps: list[float], alpha: float = 0.05) -> list[bool]:
    order = sorted(range(len(ps)), key=lambda i: (math.isnan(ps[i]), ps[i]))
    ok, out = True, [False] * len(ps)
    for rank, i in enumerate(order):
        ok = ok and not math.isnan(ps[i]) and ps[i] <= alpha / (len(ps) - rank)
        out[i] = ok
    return out


def decide(c: dict, thirds: list[dict], own: float, floors: bool) -> tuple[str, list[bool]]:
    p1, p2 = c["T_minus_B1"]["p"], c["T_minus_B2"]["p"]
    m1, m2 = c["T_minus_B1"]["mean"], c["T_minus_B2"]["mean"]
    h1, h2 = holm([p1, p2])

    def pos(key):
        return sum(1 for th in thirds if (th[key]["mean"] or 0) > 0)
    if not floors:
        return "TOO FEW", [h1, h2]
    if h1 and h2 and m1 > 0 and m2 > 0 and pos("T_minus_B1") >= 2 \
            and pos("T_minus_B2") >= 2 and own > 0:
        return "NESTING EDGE", [h1, h2]
    if h1 and h2 and m1 < 0 and m2 < 0:
        return "INVERTED", [h1, h2]
    return "NULL", [h1, h2]


def analyse(rows: list[dict]) -> dict:
    used = [r for r in rows if not r["dropped"]]
    allT = [t for r in used for t in r["T"]]
    n_pairs = sum(len(r["pairs"]) for r in used)
    n_sym_T = sum(1 for r in used if r["T"])
    res = {"symbols_used": len(used), "dropped": [r["symbol"] for r in rows if r["dropped"]],
           "n_T": len(allT), "n_B2": sum(len(r["B2"]) for r in used), "n_pairs": n_pairs,
           "n_symbols_with_T": n_sym_T, "n_B1_pool": sum(r["n_B1"] for r in used)}
    res["by_horizon"] = {k: contrasts(used, k) for k in HORIZONS}
    res["T_own"] = {k: ttest([_m([t[f"r{k}"] for t in r["T"]]) for r in used if r["T"]])
                    for k in HORIZONS}
    res["B2_own"] = ttest([_m([b[f"r{PRIMARY}"] for b in r["B2"]]) for r in used if r["B2"]])
    res["B1_matched_own"] = ttest([_m([b[f"r{PRIMARY}"] for _, b in r["pairs"]])
                                   for r in used if r["pairs"]])
    res["T_planR"] = ttest([_m([t["R"] for t in r["T"]]) for r in used if r["T"]])
    for side in (True, False):
        sub = [{**r, "T": [t for t in r["T"] if t["bull"] == side],
                "B2": [b for b in r["B2"] if b["bull"] == side],
                "pairs": [p for p in r["pairs"] if p[0]["bull"] == side]} for r in used]
        res["bull" if side else "bear"] = contrasts(sub, PRIMARY)
    ss = sorted(t["session"] for t in allT)
    thirds = []
    if len(ss) >= 3:
        cuts = [ss[0], ss[len(ss) // 3], ss[2 * len(ss) // 3], None]
        thirds = [contrasts(used, PRIMARY, cuts[j], cuts[j + 1]) for j in range(3)]
        res["third_bounds"] = cuts[:3]
    res["thirds"] = thirds
    floors = n_sym_T >= FLOOR_SYMBOLS and len(allT) >= FLOOR_T and n_pairs >= FLOOR_PAIRS
    own = res["T_own"][PRIMARY][0]
    label, hp = decide(res["by_horizon"][PRIMARY], thirds, own, floors)
    res["holm_pass"] = {"T_minus_B1": hp[0], "T_minus_B2": hp[1]}
    res["floors_met"] = floors
    res["label"] = label
    if allT:
        qs = np.quantile([t["size"] for t in allT], [1 / 3, 2 / 3])
        res["S2_size"] = {nm: _m([t[f"r{PRIMARY}"] for t in allT if f(t["size"])])
                          for nm, f in (("small", lambda s: s <= qs[0]),
                                        ("mid", lambda s: qs[0] < s <= qs[1]),
                                        ("large", lambda s: s > qs[1]))}
        res["S2_age"] = {nm: _m([t[f"r{PRIMARY}"] for t in allT
                                 if t["age"] is not None and lo <= t["age"] <= hi])
                         for nm, lo, hi in (("1-5", 1, 5), ("6-20", 6, 20), ("21+", 21, 10**6))}
    pl = [r for r in used if r.get("P") and r["T"]]
    if pl:
        d = [_m([t[f"r{PRIMARY}"] for t in r["T"]]) - _m([p[f"r{PRIMARY}"] for p in r["P"]])
             for r in pl if _m([t[f"r{PRIMARY}"] for t in r["T"]]) is not None
             and _m([p[f"r{PRIMARY}"] for p in r["P"]]) is not None]
        res["S3_T_minus_placebo"] = ttest(d)
        res["S3_n_placebo_events"] = sum(len(r["P"]) for r in used if r.get("P"))
    return res


def side_read_15m() -> dict:
    with sqlite3.connect(DB) as con:
        syms = [r[0] for r in con.execute(
            "select distinct symbol from bars where interval='15m' and symbol like '%.NS'")]
    rows = [worker((s[:-3], "15m", WATCH_15M, False)) for s in syms]
    T = [t for r in rows if r and not r["dropped"] for t in r["T"]]
    return {"symbols": syms, "n_T": len(T), "mean_r5": _m([t["r5"] for t in T])}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--procs", type=int, default=7)
    ap.add_argument("--fetch", action="store_true", help="fetch and freeze the 1h panel")
    a = ap.parse_args()
    if a.fetch:
        fetch_panel()
        return 0
    syms = [r["symbol"] for r in json.loads(PANEL.read_text(encoding="utf-8"))["symbols"]]
    with Pool(a.procs) as p:
        rows = [r for r in p.imap_unordered(worker, [(s, "1h", WATCH, True) for s in syms]) if r]
    res = {"as_of": date.today().isoformat(), "panel": "nifty500[300:500], 1h, 730d",
           **analyse(rows), "S1_15m": side_read_15m()}
    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "dropped"}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

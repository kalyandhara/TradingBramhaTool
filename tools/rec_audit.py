"""rec_audit.py — what happened to every stock the desk recommended (A1).

Pure functions: no network, no DB. `rec_audit_job.py` feeds them prices and
stores the result. Design and rationale: trading-wiki
`analyses/Recommendation-Audit-Roadmap.md`.

Unit — the EPISODE
------------------
One stock's run on the list. `daily_opportunities` re-lists the same name day
after day and, before R0's weekday schedule, re-saved Friday's list on Saturday
and Sunday; counting rows would count one idea five times. So:
  * a run date maps to the last trading session on or before it (weekend → Fri);
  * a re-appearance within MERGE_GAP_DAYS of the previous one extends the
    episode; the first appearance supplies every attribute (rank, score, …).

Entry — the NEXT session's open
-------------------------------
The list is made after the close; the stored close was not tradable. Entry is
the open of the first session after the recommendation session.

Every return is also measured against benchmarks over the SAME dates (open on
the entry day → close on the exit day): NIFTY 500 (market), Smallcap 250 (the
size most picks live in) and the pick's sector index where one maps.

Direction — stored as price facts, judged by the signal's side
--------------------------------------------------------------
`ret_21 = -8` always means the stock fell 8%. A row's `side` says what the signal
claimed: 'long' (the default), 'short' (a bearish scanner) or 'neutral' (no claim).
Every judgement — failure, rates, t, proposals, verdicts — first goes through
`directional`, which flips shorts and blanks neutrals.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

MERGE_GAP_DAYS = 14
HORIZONS: tuple[int, ...] = (5, 10, 21, 63)
#: The audit's headline horizon (sessions). A month of trading.
HEADLINE_H = 21
MATURE_H = HEADLINE_H

# ── Failure + post-mortem thresholds — every one an untested prior ───────────
FAIL_RET_PCT = -5.0          # raw 21-session return at or below this …
FAIL_EXCESS_PCT = -5.0       # … or excess vs NIFTY 500 at or below this
MARKET_FALL_PCT = -3.0       # benchmark fell at least this much over the window
DRAG_TOLERANCE_PCT = -2.0    # and the pick did no worse than this vs it
EVENT_GAP_PCT = -7.0         # one session's close-to-close at or below this
SETUP_FAIL_SESSIONS = 5      # broke stop / 20-day low within this many sessions
CHASED_ABOVE_EMA_PCT = 10.0  # rec close this far above EMA 20 = extended entry
ILLIQUID_TURNOVER_RS = 1e7   # 10-session average traded value below ₹1 Cr
# Pick-day warnings (spec 2026-11-28): knowable on the pick day, ≤ 35 bars each.
THIN_VOL_NEAR_HIGH = 0.97    # untested prior: close within 3% of its 20-session high …
THIN_VOL_RATIO = 0.70        # untested prior: … on 5-session volume < 70% of the 20-session mean
SECTOR_LAG_PTS = -3.0        # untested prior: sector 20-session return vs NIFTY 500, in pts
ATR_EXPANSION = 1.5          # untested prior: ATR14 now vs ATR14 twenty sessions earlier
PICK_SPIKE_PCT = 8.0         # untested prior: pick-day close vs the previous close
#: A one-session move this large is read as an unadjusted corporate action
#: (split/bonus), not a price move: NSE circuit bands cap most stocks at ±20%.
#: HEG printed −62.6% on 2026-09-07 then traded on at the new level.
SPLIT_SUSPECT_PCT = 35.0
#: A run date on which at least this many picks share an identical stored close with
#: another pick holds other stocks' prices (downloads crossed between threads). Two
#: can coincide; the five bad dates had 7-62, and the 65 clean ones had none.
CONTAMINATED_MIN_ROWS = 4
#: After splits, a stored close further than this from the stock's own bars means the
#: plan's levels cannot be compared with those bars.
LEVEL_MISMATCH_PCT = 10.0
#: Plan outcomes that say what the price did. The others (`not_tradable`,
#: `bad_levels`) are plans that could not be judged, and stay out of every rate.
PLAN_JUDGED: tuple[str, ...] = ("target_first", "stop_first", "ambiguous", "neither")
MIN_N = 30                   # attribution cells below this are "insufficient"

#: Primary-tag precedence: the first that applies explains the failure.
TAG_ORDER: tuple[str, ...] = ("NO_DATA", "MARKET_DRAG", "SECTOR_DRAG", "EVENT_GAP",
                              "SETUP_FAILED", "CHASED", "WARNING_IGNORED",
                              "ILLIQUID")
UNEXPLAINED = "STOCK_SPECIFIC"


# ──────────────────────────────────────────────────────────────────────────────
# Direction
# ──────────────────────────────────────────────────────────────────────────────
_FLIP_PREFIX = ("ret_", "excess_", "mkt_", "sec_")
_FLIP = ("ext_vs_ema20",)
#: (best-for-a-long, worst-for-a-long): a short swaps them, negating % moves.
_SWAP_NEG = (("mfe", "mae"), ("best_day", "worst_day"))
_SWAP = (("days_to_mfe", "days_to_mae"), ("broke_high20_by", "broke_low20_by"))
_JUDGED_PREFIX = ("ret_", "excess_")


def directional(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of `df` with every move expressed in the signal's direction: a short's
    returns, excesses and benchmark moves are negated and its best/worst swapped, so
    positive means the signal was right. A neutral row's returns are blanked, so it
    is never judged. No `side` column = all long. Applying it twice changes nothing."""
    if "side" not in df or "_directional" in df:
        return df
    out = df.copy()
    out["_directional"] = True
    short, neutral = out["side"].eq("short"), out["side"].eq("neutral")
    if not (short.any() or neutral.any()):
        return out
    num = lambda c: pd.to_numeric(out[c], errors="coerce")       # noqa: E731
    for c in [c for c in out if str(c).startswith(_FLIP_PREFIX) or c in _FLIP]:
        out[c] = num(c).where(~short, -num(c))
        if c.startswith(_JUDGED_PREFIX):
            out[c] = out[c].where(~neutral)
    for pairs, sign in ((_SWAP_NEG, -1), (_SWAP, 1)):
        for a, b in pairs:
            va = num(a) if a in out else pd.Series(float("nan"), index=out.index)
            vb = num(b) if b in out else pd.Series(float("nan"), index=out.index)
            for c, own, other in ((a, va, vb), (b, vb, va)):
                if c in out:
                    out[c] = own.where(~short, sign * other)
    return out


def directional_row(ep: pd.Series | dict) -> pd.Series | dict:
    """`directional` for one episode (a dict or a row)."""
    if ep.get("side") not in ("short", "neutral") or ep.get("_directional") is True:
        return ep
    return directional(pd.DataFrame([dict(ep)])).iloc[0]


# ──────────────────────────────────────────────────────────────────────────────
# Episodes
# ──────────────────────────────────────────────────────────────────────────────
def rec_session(run_date, sessions: pd.DatetimeIndex) -> pd.Timestamp | None:
    """Last session on or before `run_date` (a Saturday run → Friday)."""
    ts = pd.Timestamp(run_date)
    i = sessions.searchsorted(ts, side="right") - 1
    return sessions[i] if i >= 0 else None


def contaminated_run_dates(recs: pd.DataFrame,
                           min_rows: int = CONTAMINATED_MIN_ROWS) -> dict[pd.Timestamp, int]:
    """{run_date: picks sharing an identical stored close with another symbol} for the
    run dates that hold other stocks' prices. Empty when `recs` stores no close."""
    if recs.empty or "close" not in recs:
        return {}
    d = recs.dropna(subset=["close"]).drop_duplicates(["run_date", "symbol"])
    shared = d.duplicated(["run_date", "close"], keep=False)
    n = shared.groupby(pd.to_datetime(d["run_date"])).sum()
    return {day: int(v) for day, v in n.items() if v >= min_rows}


def build_episodes(recs: pd.DataFrame, sessions: pd.DatetimeIndex,
                   source: str = "opportunity",
                   by: tuple[str, ...] = ("symbol",)) -> pd.DataFrame:
    """Rows of (run_date, symbol, …) → one row per episode.

    Adds: episode_id, source, rec_date (session), last_rec_date, appearances.
    Attributes come from the episode's first appearance. `by` is the episode key:
    ("symbol",) for a shortlist; ("scanner", "symbol") for raw scanner hits (A3),
    where two scanners firing on one name are two ideas, not one.
    """
    if recs.empty:
        return recs.assign(episode_id=[], source=[], rec_date=[],
                           last_rec_date=[], appearances=[])
    df = recs.copy()
    df["rec_date"] = [rec_session(d, sessions) for d in df["run_date"]]
    df = df.dropna(subset=["rec_date"])
    # One row per (symbol, session): a weekend re-save is the Friday pick again.
    key = list(by)
    df = (df.sort_values(key + ["rec_date", "run_date"])
            .drop_duplicates(key + ["rec_date"], keep="first"))
    gap = df.groupby(key)["rec_date"].diff().dt.days
    df["_new"] = gap.isna() | (gap > MERGE_GAP_DAYS)
    df["_ep"] = df.groupby(key)["_new"].cumsum()
    g = df.groupby(key + ["_ep"], sort=False)
    first = g.head(1).set_index(key + ["_ep"])
    first["last_rec_date"] = g["rec_date"].max()
    first["appearances"] = g.size()
    out = first.reset_index().drop(columns=["_ep", "_new"])
    out["source"] = source
    ident = out[key].astype(str).agg(":".join, axis=1)
    out["episode_id"] = (out["source"] + ":" + ident + ":"
                         + pd.to_datetime(out["rec_date"]).dt.strftime("%Y-%m-%d"))
    return out.sort_values(["rec_date", "symbol"]).reset_index(drop=True)


# ──────────────────────────────────────────────────────────────────────────────
# One episode's outcome
# ──────────────────────────────────────────────────────────────────────────────
def _pct(a, b) -> float | None:
    if a is None or b is None or not b or pd.isna(a) or pd.isna(b):
        return None
    return (float(a) / float(b) - 1.0) * 100.0


def _window_ret(bars: pd.DataFrame | None, start: pd.Timestamp,
                end: pd.Timestamp) -> float | None:
    """Open on `start` → close on `end`; None when either session is missing."""
    if bars is None or bars.empty or start not in bars.index or end not in bars.index:
        return None
    return _pct(bars.at[end, "close"], bars.at[start, "open"])


def _ret20(series: pd.DataFrame | None, day: pd.Timestamp) -> float | None:
    """% close-to-close over the 20 sessions ending `day`, on the series' own bars."""
    if series is None or series.empty:
        return None
    c = series.loc[series.index <= day, "close"]
    return _pct(c.iloc[-1], c.iloc[-21]) if len(c) >= 21 else None


def _atr14(bars: pd.DataFrame) -> pd.Series:
    """14-session simple mean of true range (prev close for the gaps)."""
    pc = bars["close"].shift(1)
    tr = pd.concat([bars["high"] - bars["low"], (bars["high"] - pc).abs(),
                    (bars["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(14).mean()


def pick_day_flags(before: pd.DataFrame, market: pd.DataFrame | None,
                   sector: pd.DataFrame | None) -> dict[str, bool | None]:
    """Four warnings knowable on the pick day, from bars up to and including it
    (`before`'s last bar). True / False, or None when the history is too short or
    the data cannot say. `market` / `sector` may run past the pick day; they are cut."""
    out: dict[str, bool | None] = dict.fromkeys(
        ("warn_thin_volume", "warn_sector_lagging", "warn_vol_expanding", "warn_pick_spike"))
    if before is None or before.empty:
        return out
    day, c = before.index[-1], before["close"]
    if len(before) >= 20 and "volume" in before:
        v20 = float(before["volume"].tail(20).mean())
        if v20 > 0:
            near_high = c.iloc[-1] >= THIN_VOL_NEAR_HIGH * c.tail(20).max()
            thin = before["volume"].tail(5).mean() < THIN_VOL_RATIO * v20
            out["warn_thin_volume"] = bool(near_high and thin)
    s, m = _ret20(sector, day), _ret20(market, day)
    if s is not None and m is not None:
        out["warn_sector_lagging"] = bool(s - m <= SECTOR_LAG_PTS)
    if len(before) >= 35:
        atr = _atr14(before)
        now, then = atr.iloc[-1], atr.iloc[-21]
        if pd.notna(now) and pd.notna(then) and then > 0:
            out["warn_vol_expanding"] = bool(now >= ATR_EXPANSION * then)
    if len(before) >= 2:
        jump = _pct(c.iloc[-1], c.iloc[-2])
        if jump is not None and abs(jump) < SPLIT_SUSPECT_PCT:   # a split/bonus is not a spike
            out["warn_pick_spike"] = bool(jump >= PICK_SPIKE_PCT)
    return out


def _level(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def plan_side(entry, stop, target) -> str | None:
    """'short' when the stop sits above the target (or, with no target, above the
    planned entry); 'long' otherwise. None without a stop."""
    entry, stop, target = _level(entry), _level(stop), _level(target)
    if stop is None:
        return None
    ref = target if target is not None else entry
    return "short" if ref is not None and stop > ref else "long"


def level_scale(rec: pd.Timestamp, splits: pd.Series | None) -> float:
    """What a price quoted on `rec` is multiplied by to match today's split-adjusted
    bars: one over the product of the splits after it (1:1 bonus → 0.5)."""
    if splits is None or splits.empty:
        return 1.0
    later = splits[(splits.index > rec) & (splits > 0)]
    return float(1.0 / later.prod()) if len(later) else 1.0


def levels_match(close, scale: float, bars: pd.DataFrame, rec: pd.Timestamp) -> bool:
    """Is the stored pick-day close (after splits) this stock's price? Compared with
    the sessions around `rec`, because some runs stored the session before it. True
    when no close was stored: nothing says otherwise."""
    close = _level(close)
    if not close:
        return True
    near = pd.concat([bars.loc[bars.index <= rec, "close"].tail(3),
                      bars.loc[bars.index > rec, "close"].head(1)])
    gap = (near / (close * scale) - 1).abs().min() * 100
    return bool(pd.isna(gap) or gap <= LEVEL_MISMATCH_PCT)


def plan_outcome(after: pd.DataFrame, stop, target,
                 side: str | None = None) -> tuple[str | None, int | None]:
    """First of stop/target touched, walking daily bars from the entry session.

    Returns (outcome, sessions_to_outcome). A bar that spans BOTH levels is
    'ambiguous' (daily bars cannot order them); stats count it as stop-first.
    'not_tradable' = the entry open was already at or past the stop or the target,
    so the plan could not have been taken. `side` defaults to `plan_side`.
    """
    stop, target = _level(stop), _level(target)
    if stop is None or after.empty:
        return None, None
    short = (side or plan_side(None, stop, target)) == "short"
    has_target = target is not None
    o = float(after["open"].iloc[0])
    past_stop = o >= stop if short else o <= stop
    past_target = has_target and (o <= target if short else o >= target)
    if past_stop or past_target:
        return "not_tradable", None
    for i, (_, b) in enumerate(after.iterrows(), 1):
        hit_stop = b["high"] >= stop if short else b["low"] <= stop
        hit_tgt = has_target and (b["low"] <= target if short else b["high"] >= target)
        if hit_stop and hit_tgt:
            return "ambiguous", i
        if hit_stop:
            return "stop_first", i
        if hit_tgt:
            return "target_first", i
    return "neither", None


def episode_outcome(ep: pd.Series | dict, bars: pd.DataFrame | None,
                    market: pd.DataFrame | None, *, smallcap: pd.DataFrame | None = None,
                    sector: pd.DataFrame | None = None,
                    as_of: date | None = None,
                    horizons: tuple[int, ...] = HORIZONS,
                    ew=None, splits: pd.Series | None = None) -> dict:
    """Everything the audit records about one episode. Never raises on thin data.

    `horizons` differ by source (Hidden Treasures is quarterly). `ew(entry_day,
    exit_day)` is the equal-weight universe return over the same dates (A3): the
    "random pick from the same pool" baseline, beside the cap-weighted indices.
    `splits` (ex-date → ratio) moves the plan's levels onto the adjusted bars.
    """
    rec = pd.Timestamp(ep["rec_date"])
    out: dict = {"episode_id": ep["episode_id"]}
    if bars is not None and as_of is not None:
        bars = bars[bars.index <= pd.Timestamp(as_of)]
    # Pick-day warnings first: they read nothing after the pick day, so no
    # later outcome (pending, split cut) may decide whether they are recorded.
    if bars is not None and not bars.empty:
        out.update(pick_day_flags(bars[bars.index <= rec], market, sector))
    after = bars[bars.index > rec] if bars is not None and not bars.empty else None
    if after is None or after.empty:
        # No session has opened since the pick (it was made on the audit date):
        # that is "not yet entered", not a missing stock.
        mk = market if market is None or as_of is None else market[market.index <= pd.Timestamp(as_of)]
        if mk is not None and not (mk.index > rec).any():
            out.update(status="pending", sessions=0)
        else:
            out.update(status="no_data", sessions=0)
        return out

    # Cut the window at a suspected corporate action: returns before it stand,
    # nothing after it is comparable. Too short to judge → set aside.
    rec_close = bars.loc[bars.index <= rec, "close"]
    path = pd.concat([rec_close.tail(1), after["close"]])
    jumps = path.pct_change().iloc[1:].abs() * 100
    bad = jumps[jumps >= SPLIT_SUSPECT_PCT]
    if not bad.empty:
        out["data_suspect_date"] = bad.index[0].date().isoformat()
        after = after[after.index < bad.index[0]]
        if after.empty:
            out.update(status="data_suspect", sessions=0)
            return out

    entry_day = after.index[0]
    entry_px = float(after["open"].iloc[0])
    status = "matured" if len(after) >= MATURE_H else "open"
    if not bad.empty and len(after) < MATURE_H:
        status = "data_suspect"
    out.update(entry_date=entry_day.date().isoformat(), entry_px=entry_px,
               sessions=len(after), status=status)

    for h in horizons:
        if len(after) < h:
            continue
        exit_day = after.index[h - 1]
        out[f"ret_{h}"] = _pct(after["close"].iloc[h - 1], entry_px)
        m = _window_ret(market, entry_day, exit_day)
        s = _window_ret(smallcap, entry_day, exit_day)
        x = _window_ret(sector, entry_day, exit_day)
        out[f"mkt_{h}"] = m
        out[f"excess_{h}"] = None if m is None else out[f"ret_{h}"] - m
        out[f"excess_sc_{h}"] = None if s is None else out[f"ret_{h}"] - s
        out[f"excess_sec_{h}"] = None if x is None else out[f"ret_{h}"] - x
        out[f"sec_{h}"] = x
        w = ew(entry_day, exit_day) if ew is not None else None
        out[f"excess_ew_{h}"] = None if w is None else out[f"ret_{h}"] - w

    out["ret_to_date"] = _pct(after["close"].iloc[-1], entry_px)
    span = max(horizons)
    win = after.head(span)
    out["mfe"] = _pct(win["high"].max(), entry_px)
    out["mae"] = _pct(win["low"].min(), entry_px)
    out["days_to_mfe"] = int(np.argmax(win["high"].to_numpy())) + 1
    out["days_to_mae"] = int(np.argmin(win["low"].to_numpy())) + 1

    scale = level_scale(rec, splits)
    stop, target = (None if v is None else v * scale
                    for v in (_level(ep.get("stop")), _level(ep.get("target"))))
    side = plan_side(ep.get("entry"), ep.get("stop"), ep.get("target"))
    comparable = levels_match(ep.get("close"), scale, bars, rec)
    if stop is None:
        po, n_po = None, None
    elif not comparable:
        po, n_po = "bad_levels", None
    else:
        po, n_po = plan_outcome(after.head(span), stop, target, side)
    out["plan_outcome"], out["plan_sessions"] = po, n_po
    out["plan_side"], out["plan_scale"] = side, scale

    before = bars[bars.index <= rec]
    if len(before) >= 1:
        ema20 = before["close"].ewm(span=20, adjust=False).mean().iloc[-1]
        out["ext_vs_ema20"] = _pct(before["close"].iloc[-1], ema20)
        out["low20_at_rec"] = float(before["low"].tail(20).min())
        out["high20_at_rec"] = float(before["high"].tail(20).max())
        if "volume" in before:
            out["turnover10_at_rec"] = float(
                (before["close"] * before["volume"]).tail(10).mean())
    day_moves = after["close"].head(span).pct_change() * 100
    out["worst_day"], out["best_day"] = ((float(day_moves.min()), float(day_moves.max()))
                                         if len(after) > 1 else (None, None))
    out["broke_low20_by"] = (
        bool((after["close"].head(SETUP_FAIL_SESSIONS) < out["low20_at_rec"]).any())
        if "low20_at_rec" in out else None)
    out["broke_high20_by"] = (
        bool((after["close"].head(SETUP_FAIL_SESSIONS) > out["high20_at_rec"]).any())
        if "high20_at_rec" in out else None)

    # Counterfactual entry studies (delayed entry T1-T5 and pullback PB at headline horizon)
    # These are long entries: a short plan's stop, or one on another scale, says nothing.
    if side != "long" or not comparable:
        stop = None

    def _measure_counterfactual(entry_idx):
        if len(after) < entry_idx + HEADLINE_H:
            return None, None, None
        d_day = after.index[entry_idx]
        d_px = float(after["open"].iloc[entry_idx])
        sub_after = after.iloc[entry_idx:]
        if len(sub_after) < HEADLINE_H:
            return None, None, None
        exit_day = sub_after.index[HEADLINE_H - 1]
        ret = _pct(sub_after["close"].iloc[HEADLINE_H - 1], d_px)
        m = _window_ret(market, d_day, exit_day)
        exc = None if m is None or ret is None else ret - m
        stopped = False
        if stop is not None:
            stopped = bool((sub_after.head(HEADLINE_H)["low"] <= stop).any())
        return ret, exc, stopped

    for delay in (1, 2, 3, 5):
        r, x, s = _measure_counterfactual(delay)
        if r is not None:
            out[f"ret_{HEADLINE_H}_t{delay}"] = r
            out[f"excess_{HEADLINE_H}_t{delay}"] = x
            out[f"stopped_t{delay}"] = s

    if len(before) >= 20:
        ema20_series = before["close"].ewm(span=20, adjust=False).mean()
        last_ema20 = ema20_series.iloc[-1]
        pb_idx = None
        for i in range(min(5, len(after))):
            if after["low"].iloc[i] <= last_ema20:
                pb_idx = i
                break
        if pb_idx is not None:
            r, x, s = _measure_counterfactual(pb_idx)
            if r is not None:
                out[f"ret_{HEADLINE_H}_pb"] = r
                out[f"excess_{HEADLINE_H}_pb"] = x
                out[f"stopped_pb"] = s

    return out


# ──────────────────────────────────────────────────────────────────────────────
# Post-mortem
# ──────────────────────────────────────────────────────────────────────────────
def _num(v) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def is_failure(o: dict, h: int = HEADLINE_H) -> bool:
    """A failure at horizon h: raw or excess return past its line, or the stop
    went first inside the horizon. Unmatured and data-suspect episodes are not judged.
    Judged in the signal's direction (`side`); a signal with no side never fails."""
    if o.get("side") == "neutral":
        return False
    o = directional_row(o)
    if o.get("status") == "no_data":
        return True
    if o.get("status") in ("data_suspect", "excluded"):
        return False
    ret, exc = _num(o.get(f"ret_{h}")), _num(o.get(f"excess_{h}"))
    if ret is None:
        return False
    stop_first = (o.get("plan_outcome") in ("stop_first", "ambiguous")
                  and (o.get("plan_sessions") or 10**9) <= h)
    return bool(ret <= FAIL_RET_PCT or (exc is not None and exc <= FAIL_EXCESS_PCT)
                or stop_first)


def postmortem_tags(ep: pd.Series | dict, o: dict, h: int = HEADLINE_H) -> list[str]:
    """Every tag that applies, in TAG_ORDER. Not exclusive; [0] is primary. For a
    bearish signal each reads the other way: MARKET_DRAG = the market rose, CHASED =
    it was already far below EMA 20, SETUP_FAILED = it broke the 20-day high."""
    o = directional_row(o)
    if o.get("status") == "no_data":
        return ["NO_DATA"]
    tags = []
    m, exc = _num(o.get(f"mkt_{h}")), _num(o.get(f"excess_{h}"))
    sec, exc_sec = _num(o.get(f"sec_{h}")), _num(o.get(f"excess_sec_{h}"))
    if m is not None and m <= MARKET_FALL_PCT and exc is not None and exc > DRAG_TOLERANCE_PCT:
        tags.append("MARKET_DRAG")
    if (sec is not None and sec <= MARKET_FALL_PCT and exc_sec is not None
            and exc_sec > DRAG_TOLERANCE_PCT):
        tags.append("SECTOR_DRAG")
    wd = _num(o.get("worst_day"))
    if wd is not None and wd <= EVENT_GAP_PCT:
        tags.append("EVENT_GAP")
    early_stop = (o.get("plan_outcome") in ("stop_first", "ambiguous")
                  and (o.get("plan_sessions") or 10**9) <= SETUP_FAIL_SESSIONS)
    if early_stop or _num(o.get("broke_low20_by")):
        tags.append("SETUP_FAILED")
    ext = _num(o.get("ext_vs_ema20"))
    if ext is not None and ext > CHASED_ABOVE_EMA_PCT:
        tags.append("CHASED")
    if str(ep.get("risk_flags") or "").strip():
        tags.append("WARNING_IGNORED")
    t10 = _num(o.get("turnover10_at_rec"))
    if t10 is not None and t10 < ILLIQUID_TURNOVER_RS:
        tags.append("ILLIQUID")
    return tags


def primary_tag(tags: list[str]) -> str:
    return tags[0] if tags else UNEXPLAINED


# ──────────────────────────────────────────────────────────────────────────────
# Aggregates
# ──────────────────────────────────────────────────────────────────────────────
def t_stat(x: pd.Series) -> float | None:
    x = pd.to_numeric(x, errors="coerce").dropna()
    if len(x) < 2 or x.std(ddof=1) == 0:
        return None
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def _col(df: pd.DataFrame, name: str) -> pd.Series:
    """Numeric column, or all-NaN when the column is absent (nothing matured)."""
    if name not in df:
        return pd.Series(float("nan"), index=df.index)
    return pd.to_numeric(df[name], errors="coerce")


def summarise(df: pd.DataFrame, h: int = HEADLINE_H) -> dict:
    """Headline numbers over episodes matured at horizon h, in the signals' direction."""
    df = directional(df)
    r, e, esc = _col(df, f"ret_{h}"), _col(df, f"excess_{h}"), _col(df, f"excess_sc_{h}")
    eew = _col(df, f"excess_ew_{h}")
    m = r.notna()
    po = df.get("plan_outcome")
    planned = po[po.notna() & m] if po is not None else pd.Series(dtype=object)
    plans = planned[planned.isin(PLAN_JUDGED)]
    decided = plans[plans != "neither"]
    return {
        "h": h, "episodes": int(len(df)), "n": int(m.sum()),
        "no_data": int((df.get("status") == "no_data").sum()),
        "pending": int((df.get("status") == "pending").sum()),
        "data_suspect": int((df.get("status") == "data_suspect").sum()),
        "excluded": int((df.get("status") == "excluded").sum()),
        "no_side": int((df["side"] == "neutral").sum()) if "side" in df else 0,
        "hit_rate": _rate(r[m] > 0),
        "beat_market_rate": _rate(e[e.notna()] > 0),
        "mean_ret": _f(r[m].mean()), "median_ret": _f(r[m].median()),
        "mean_excess": _f(e.mean()), "median_excess": _f(e.median()),
        "t_excess": t_stat(e),
        "median_excess_smallcap": _f(esc.median()), "t_excess_smallcap": t_stat(esc),
        **_weekly(df, e, esc),
        "median_excess_ew": _f(eew.median()), "beat_ew_rate": _rate(eew[eew.notna()] > 0),
        "t_excess_ew_weekly": weekly_t(df, eew),
        "median_mfe": _f(_col(df, "mfe")[m].median()),
        "median_mae": _f(_col(df, "mae")[m].median()),
        "plans": int(len(plans)),
        "plans_not_tradable": int((planned == "not_tradable").sum()),
        "plans_bad_levels": int((planned == "bad_levels").sum()),
        "target_first_rate": _rate(decided == "target_first") if len(decided) else None,
        "failures": int(df.get("failure", pd.Series(dtype=bool)).fillna(False).sum()),
    }


def _weekly(df: pd.DataFrame, e: pd.Series, esc: pd.Series) -> dict:
    """Significance with picks grouped by ENTRY WEEK. Picks entered the same week
    ride the same tape, so 483 August picks are ~8 observations, not 483; the
    per-pick t overstates confidence. This t is over weekly mean excesses."""
    if "entry_date" not in df:
        return {"weeks": 0, "t_excess_weekly": None, "t_excess_smallcap_weekly": None}
    wk = pd.to_datetime(df["entry_date"], errors="coerce").dt.to_period("W")
    w1 = e.groupby(wk).mean().dropna()
    w2 = esc.groupby(wk).mean().dropna()
    return {"weeks": int(len(w1)), "t_excess_weekly": t_stat(w1),
            "t_excess_smallcap_weekly": t_stat(w2)}


def weekly_t(df: pd.DataFrame, x: pd.Series) -> float | None:
    """t over weekly mean values of `x`, picks grouped by entry week."""
    if "entry_date" not in df:
        return None
    wk = pd.to_datetime(df["entry_date"], errors="coerce").dt.to_period("W")
    return t_stat(x.groupby(wk).mean().dropna())


def _rate(mask: pd.Series) -> float | None:
    return round(float(mask.mean()) * 100, 1) if len(mask) else None


def _f(v) -> float | None:
    return None if v is None or pd.isna(v) else round(float(v), 2)


def attribution(df: pd.DataFrame, by: str, h: int = HEADLINE_H,
                min_n: int = MIN_N) -> pd.DataFrame:
    """Median/mean excess, hit rate, n and t per value of `by`. Multi-valued
    text columns (comma lists like family_names) count an episode once per value."""
    df = directional(df)
    col = f"excess_{h}"
    d = df[df[col].notna()].copy() if col in df else df.iloc[0:0]
    if d.empty or by not in d:
        return pd.DataFrame(columns=[by, "n", "median_excess", "mean_excess",
                                     "beat_market_rate", "t", "sufficient"])
    if (not pd.api.types.is_numeric_dtype(d[by])
            and d[by].astype(str).str.contains(",").any()):
        d = d.assign(**{by: d[by].fillna("").astype(str).str.split(r",\s*")}).explode(by)
    d[by] = d[by].fillna("(none)").replace("", "(none)")
    rows = []
    for key, g in d.groupby(by):
        e = pd.to_numeric(g[col], errors="coerce")
        rows.append({by: key, "n": len(g), "median_excess": _f(e.median()),
                     "mean_excess": _f(e.mean()), "beat_market_rate": _rate(e > 0),
                     "t": None if t_stat(e) is None else round(t_stat(e), 2),
                     "sufficient": len(g) >= min_n})
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def cohorts(df: pd.DataFrame, horizons: tuple[int, ...] = HORIZONS) -> pd.DataFrame:
    """Recommendation month × horizon: n, median excess, beat-market rate."""
    df = directional(df)
    if df.empty:
        return pd.DataFrame()
    d = df.assign(month=pd.to_datetime(df["rec_date"]).dt.to_period("M").astype(str))
    rows = []
    for mth, g in d.groupby("month"):
        row = {"month": mth, "episodes": len(g)}
        for h in horizons:
            e = _col(g, f"excess_{h}").dropna()
            row[f"n_{h}"] = len(e)
            row[f"med_excess_{h}"] = _f(e.median()) if len(e) else None
            row[f"beat_{h}"] = _rate(e > 0) if len(e) else None
        rows.append(row)
    return pd.DataFrame(rows)


def paper_portfolio(df: pd.DataFrame, bars: dict[str, pd.DataFrame],
                    market: pd.DataFrame, hold: int = HEADLINE_H) -> pd.DataFrame:
    """₹1 into every episode at its entry open, held `hold` sessions, then left
    in cash at its exit value. A shadow ₹1 goes into the market over the SAME
    dates. Returns date-indexed average P&L per rupee deployed so far
    (`basket`, `market`, as 1 + return) and `active` positions.

    Buy-and-hold per position, not a daily-rebalanced basket: rebalancing a
    basket of volatile small caps every day bleeds (volatility drag) and would
    not match the per-episode returns the rest of the audit reports — the
    first backfill showed −14% for that basket against a +1.2% median excess.

    A bearish signal sells ₹1 short, and so does its shadow; a neutral one is skipped.
    """
    paths, shadows = [], []
    for _, ep in df.iterrows():
        b = bars.get(ep["symbol"])
        if b is None or pd.isna(ep.get("entry_date")) or ep.get("side") == "neutral":
            continue
        start = pd.Timestamp(ep["entry_date"])
        held = b[b.index >= start].head(hold)
        mk = market[market.index >= start].head(len(held))
        if held.empty or mk.empty:
            continue
        p, s = held["close"] / held["open"].iloc[0], mk["close"] / mk["open"].iloc[0]
        short = ep.get("side") == "short"
        paths.append(2 - p if short else p)
        shadows.append(2 - s if short else s)
    if not paths:
        return pd.DataFrame(columns=["basket", "market", "active"])
    idx = market.index[(market.index >= min(p.index[0] for p in paths))
                       & (market.index <= max(p.index[-1] for p in paths))]

    def _avg(series: list[pd.Series]) -> pd.Series:
        # Before entry: not deployed (NaN, excluded). After exit: frozen value.
        m = pd.concat([s.reindex(idx).where(idx >= s.index[0]).ffill()
                       .where(idx >= s.index[0]) for s in series], axis=1)
        return m.mean(axis=1)

    active = pd.concat([pd.Series(1, index=p.index).reindex(idx) for p in paths],
                       axis=1).sum(axis=1)
    return pd.DataFrame({"basket": _avg(paths), "market": _avg(shadows),
                         "active": active.astype(int)})


def max_drawdown(equity: pd.Series) -> float | None:
    if equity is None or equity.empty:
        return None
    return _f(((equity / equity.cummax()) - 1).min() * 100)


# ──────────────────────────────────────────────────────────────────────────────
# Proposed changes (A3) — written for the owner to accept or reject, never applied
# ──────────────────────────────────────────────────────────────────────────────
PROPOSAL_T = 2.0          # |t| over ENTRY-WEEK means, not over picks
PROPOSAL_MIN_MONTHS = 2   # a slice must hold up across more than one monthly batch


def slice_rows(df: pd.DataFrame, by: str, h: int = HEADLINE_H,
               min_n: int = MIN_N) -> list[dict]:
    """Per value of `by`: n, median excess, the entry-week t and how many
    recommendation months the value appears in. Comma lists are exploded. `sides`
    names the directions the slice's signals pointed."""
    df = directional(df)
    col, ew = f"excess_{h}", f"excess_ew_{h}"
    if df.empty or by not in df or col not in df:
        return []
    d = df[df[col].notna()].copy()
    if not pd.api.types.is_numeric_dtype(d[by]):
        d[by] = d[by].fillna("").astype(str).str.split(r",\s*")
        d = d.explode(by)
    d[by] = d[by].fillna("(none)").replace("", "(none)")
    out = []
    for key, g in d.groupby(by):
        e = pd.to_numeric(g[col], errors="coerce")
        months = pd.to_datetime(g["rec_date"]).dt.to_period("M").nunique()
        w = pd.to_numeric(g[ew], errors="coerce") if ew in g else None
        out.append({"slice": by, "value": str(key), "n": int(len(g)),
                    "median_excess": _f(e.median()), "t_weekly": weekly_t(g, e),
                    "median_excess_ew": None if w is None else _f(w.median()),
                    "t_weekly_ew": None if w is None else weekly_t(g, w),
                    "months": int(months), "sufficient": len(g) >= min_n,
                    "sides": sorted(set(g["side"].dropna())) if "side" in g else ["long"]})
    return out


def propose(df: pd.DataFrame, by: tuple[str, ...], h: int = HEADLINE_H,
            min_n: int = MIN_N) -> list[dict]:
    """Slices that clear n >= min_n, |entry-week t| >= PROPOSAL_T and appear in
    >= PROPOSAL_MIN_MONTHS monthly batches, each with a one-line proposal. The
    owner decides; nothing here changes a weight.

    Both benchmarks must say the same thing: NIFTY 500 and the equal-weight NIFTY
    500, each with its median and its t on the same side. The index alone let nine
    scanner slices through that only showed the average stock lagging it. A missing
    equal-weight reading is no evidence, so no proposal."""
    def clears(t, med, sign) -> bool:
        return t is not None and med is not None and sign * t >= PROPOSAL_T and sign * med > 0

    out = []
    for col in by:
        for r in slice_rows(df, col, h, min_n):
            t, t_ew = r["t_weekly"], r["t_weekly_ew"]
            sign = 1 if (t or 0) > 0 else -1
            if (not r["sufficient"] or r["months"] < PROPOSAL_MIN_MONTHS
                    or r["value"] == "(none)" or not clears(t, r["median_excess"], sign)
                    or not clears(t_ew, r["median_excess_ew"], sign)):
                continue
            way = "up" if sign > 0 else "down"
            kind = {("short",): " (bearish: + means the stocks lagged NIFTY 500)",
                    ("long", "short"): " (two-way: + means the signal was right)"
                    }.get(tuple(r["sides"]), "")
            r["proposal"] = (f"{col} = {r['value']}{kind}: n={r['n']}, median {h}-session "
                             f"excess {r['median_excess']:+.2f}%, entry-week t={t:.2f} "
                             f"(vs the average stock {r['median_excess_ew']:+.2f}%, "
                             f"t={t_ew:.2f}) over {r['months']} months -> review weight {way}")
            r["direction"] = way
            out.append(r)
    return out

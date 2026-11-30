#!/usr/bin/env python3
"""
business_direction.py — B-?: where is the business heading, and what are you paying
for that direction?

Pure computation over already-fetched payloads (no network inside this module).
Four direction axes, each three-state (score / verdict / missing):

  * trajectory          — accelerating or decelerating? (revenue/profit YoY vs 3Y CAGR,
                          margin trend)
  * valuation_vs_history— cheap vs this business's own history? (P/E vs own 3Y median
                          year-end PE, P/B vs own median)
  * earnings_quality    — is the profit real? (FCF vs net profit, FCF negative streak,
                          debtor days trend, dividend coverage)
  * capital_allocation  — where is money deployed? (reinvestment rate, ROCE trend)

A combined `direction_word` (IMPROVING / STABLE / DETERIORATING) and `direction_score`
are the mean of the axes that scored. Context, not a signal — no BUY/SELL, no master
/100. Missing input → score=None, never a neutral 50.

Usage
-----
    from business_direction import assess
    res = assess("TITAN.NS", fundamentals=info, deep=deep, closes=price_series)
    # -> {symbol, axes, direction_word, direction_score, coverage}

    py -3 tools/business_direction.py TITAN.NS --json out.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from typing import Any

__all__ = [
    "assess",
    "main",
    "_curve",
    "_axis",
]

# ---------------------------------------------------------------------------
# Scoring primitives
# ---------------------------------------------------------------------------


def _f(v: Any) -> float | None:
    """Coerce to float; None for anything missing / non-numeric / NaN."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _curve(
    value: float | None,
    anchors: tuple[tuple[float, int], ...],
    lower_is_better: bool,
) -> int | None:
    """Map a value onto a 0-100 score off percentile anchors.

    None in → None out (missing is never scored 50). Below the first anchor →
    floor score; above the last → ceiling; else piecewise-linear interpolate,
    rounded. Floor is 10 for ascending, 100 for descending (and vice versa for
    ceiling) so the extremes are symmetric.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:  # NaN
        return None

    pts = anchors
    ascending = pts[-1][1] >= pts[0][1]
    if v <= pts[0][0]:
        return 10 if ascending else 100
    if v >= pts[-1][0]:
        return 100 if ascending else 10
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if v <= x1:
            return y1 if x1 == x0 else round(y0 + (y1 - y0) * (v - x0) / (x1 - x0))
    return 100 if ascending else 10


def _axis(
    axis: str,
    label: str,
    parts: list[tuple[str, int | None, str]],
    agg: str = "mean",
) -> dict[str, Any]:
    """Combine an axis's sub-scores into one result dict.

    `parts` is (metric name, band score, human-readable driver text). Missing
    sub-scores (None) are dropped; if nothing resolved the axis scores None.
    agg="mean" → plain mean of available sub-scores.
    agg="min_drag" → 50/50 blend of mean and worst sub-score (a single bad input
    is not compensable).

    Returned shape mirrors fundamental_score._axis:
    {axis, label, score, verdict, drivers, missing, n_used, n_possible}
    """
    got = [(n, s, d) for n, s, d in parts if s is not None]
    missing = [n for n, s, _ in parts if s is None]
    n_possible = len(parts)

    if not got:
        return {
            "axis": axis,
            "label": label,
            "score": None,
            "verdict": None,
            "drivers": "",
            "missing": missing,
            "n_used": 0,
            "n_possible": n_possible,
        }

    mean = sum(s for _, s, _ in got) / len(got)
    worst = min(s for _, s, _ in got)
    if agg == "min_drag":
        score = round(0.5 * mean + 0.5 * worst)
    else:
        score = round(mean)

    # Verdict word follows the shared cut points: >=70 strong, >=50 moderate,
    # >=35 weak, else poor. Individual axes may override the vocab.
    if score >= 70:
        verdict = "STRONG"
    elif score >= 50:
        verdict = "MODERATE"
    elif score >= 35:
        verdict = "WEAK"
    else:
        verdict = "POOR"

    return {
        "axis": axis,
        "label": label,
        "score": score,
        "verdict": verdict,
        "drivers": ", ".join(d for _, _, d in got if d),
        "missing": missing,
        "n_used": len(got),
        "n_possible": n_possible,
    }


# ---------------------------------------------------------------------------
# Local percentile anchors (starting point; tune via calibrate_bands.py later)
# ---------------------------------------------------------------------------
# Each: ((threshold, score), ...) five percentile anchors p10→p90 mapped to
# 20→95 (ascending) or 95→20 (descending). The curve interpolates between them.
_ANCHORS: dict[str, tuple[tuple[float, int], ...]] = {
    # Trajectory: YoY growth minus 3Y CAGR, in percentage points (higher = better)
    "rev_yoy_gap": ((-20, 20), (-5, 35), (5, 55), (15, 80), (30, 95)),
    "profit_yoy_gap": ((-20, 20), (-5, 35), (5, 55), (15, 80), (30, 95)),
    # Earnings consistency: margin coefficient of variation (lower = better)
    "margin_cv": ((0.05, 95), (0.09, 80), (0.19, 55), (0.42, 35), (0.89, 20)),
    # Valuation vs own history: premium/discount to own median PE (lower = better)
    "premium_discount_pct": ((-40, 95), (-15, 80), (0, 55), (25, 35), (60, 20)),
    "pb_premium_discount_pct": ((-40, 95), (-15, 80), (0, 55), (25, 35), (60, 20)),
    # Earnings quality: FCF minus net profit, % of profit (higher = better)
    "fcf_profit_gap_pct": ((-40, 20), (-15, 35), (0, 55), (15, 80), (40, 95)),
    "fcf_negative_streak": ((0, 95), (1, 50), (2, 20)),  # years, lower = better
    "debtor_days_change_pp": ((-30, 95), (-10, 80), (0, 55), (15, 35), (40, 20)),  # lower = better
    "div_coverage_pct": ((200, 95), (150, 80), (100, 55), (50, 35), (0, 20)),  # higher = better
    # Capital allocation: capex/depreciation (moderate = best) and ROCE trend (pp YoY)
    "reinvestment_rate": ((0, 95), (25, 80), (50, 55), (100, 35), (200, 20)),
    "roce_trend_pp": ((-6, 20), (-3, 35), (-0.69, 55), (1.38, 80), (6, 95)),
}

# ---------------------------------------------------------------------------
# Direction-word cut points
# ---------------------------------------------------------------------------
_DIRECTION_CUTS = (
    (70, "IMPROVING"),
    (50, "STABLE"),
    (0, "DETERIORATING"),
)


def _direction_word(score: float | None) -> str | None:
    if score is None:
        return None
    for cut, word in _DIRECTION_CUTS:
        if score >= cut:
            return word
    return "DETERIORATING"


# ---------------------------------------------------------------------------
# Axis scorers
# ---------------------------------------------------------------------------
def _score_trajectory(fundamentals: dict | None, deep: dict | None) -> dict[str, Any]:
    """Is the business accelerating or decelerating?

    Inputs: revenue YoY vs 3Y CAGR gap; profit YoY vs 3Y CAGR gap; margin CV.
    agg = mean. A name whose 1Y growth far exceeds its 3Y CAGR is improving;
    the reverse is deteriorating.
    """
    d = deep or {}
    annual = d.get("annual") or []

    rev_yoy = _f(d.get("revenue_yoy")) or _next_annual(annual, "revenue_yoy")
    pro_yoy = _f(d.get("profit_yoy")) or _next_annual(annual, "profit_yoy")
    rev_cagr_3y = _f(d.get("revenue_cagr_3y"))
    pro_cagr_3y = _f(d.get("profit_cagr_3y"))
    margin_cv = _f(d.get("margin_cv"))
    if margin_cv is None and annual:
        margins = [
            _f(a.get("net_margin"))
            for a in annual
            if _f(a.get("net_margin")) is not None
        ]
        margin_cv = _cv(margins)

    parts: list[tuple[str, int | None, str]] = []
    if rev_yoy is not None and rev_cagr_3y is not None:
        gap = round(rev_yoy - rev_cagr_3y, 1)
        parts.append(
            (
                "rev_yoy_gap",
                _curve(gap, _ANCHORS["rev_yoy_gap"], False),
                f"Rev YoY {rev_yoy:.1f}% vs 3Y CAGR {rev_cagr_3y:.1f}% ({gap:+.1f}pp)",
            )
        )
    if pro_yoy is not None and pro_cagr_3y is not None:
        gap = round(pro_yoy - pro_cagr_3y, 1)
        parts.append(
            (
                "profit_yoy_gap",
                _curve(gap, _ANCHORS["profit_yoy_gap"], False),
                f"Profit YoY {pro_yoy:.1f}% vs 3Y CAGR {pro_cagr_3y:.1f}% ({gap:+.1f}pp)",
            )
        )
    if margin_cv is not None:
        parts.append(
            ("margin_cv", _curve(margin_cv, _ANCHORS["margin_cv"], True), f"margin CV {margin_cv:.2f}")
        )

    return _axis("trajectory", "Trajectory", parts, agg="mean")


def _next_annual(annual: list[dict], key: str) -> float | None:
    """First non-None value for `key` across annual rows (newest first)."""
    for a in annual:
        v = _f(a.get(key))
        if v is not None:
            return v
    return None


def _cv(values: list[float]) -> float | None:
    """Coefficient of variation (sd / |mean|)."""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return None
    mean = sum(vals) / len(vals)
    if mean == 0:
        return None
    var = sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)
    return (var ** 0.5) / abs(mean)


def _score_valuation_vs_history(
    fundamentals: dict | None,
    deep: dict | None,
    closes: Any | None = None,
) -> dict[str, Any]:
    """Is price cheap vs this business's own history?

    Inputs: current P/E vs median year-end P/E over available periods (from
    `fundamental_panel.pe_at_year_ends`); same for P/B if resolvable.
    agg = mean over sub-scores that resolved. Fewer than 2 priced year-ends →
    missing.
    """
    import fundamental_panel as fpan

    f = fundamentals or {}
    d = deep or {}
    annual = d.get("annual") or []

    band = fpan.pe_at_year_ends(annual, closes)
    pe_now = _f(f.get("pe"))
    pb_now = _f(f.get("pb"))

    parts: list[tuple[str, int | None, str]] = []
    if band and pe_now is not None:
        pes = [b["pe"] for b in band if b.get("pe") is not None]
        if len(pes) >= 2:
            median_pe = statistics.median(pes)
            prem = round((pe_now - median_pe) / median_pe * 100, 1)
            parts.append(
                (
                    "premium_discount_pct",
                    _curve(prem, _ANCHORS["premium_discount_pct"], True),
                    f"P/E {pe_now:.1f}x vs own 3Y median {median_pe:.1f}x ({prem:+.1f}%)",
                )
            )
    if band and pb_now is not None:
        # Year-end book values aren't in `annual`; use current P/B vs own median
        # approximated from band price/book if resolvable — otherwise skip P/B.
        pbs = [b.get("pb") for b in band if b.get("pb") is not None]
        if len(pbs) >= 2:
            median_pb = statistics.median(pbs)
            prem = round((pb_now - median_pb) / median_pb * 100, 1)
            parts.append(
                (
                    "pb_premium_discount_pct",
                    _curve(prem, _ANCHORS["pb_premium_discount_pct"], True),
                    f"P/B {pb_now:.1f}x vs own median {median_pb:.1f}x ({prem:+.1f}%)",
                )
            )

    return _axis("valuation_vs_history", "Valuation vs History", parts, agg="mean")


def _score_earnings_quality(
    fundamentals: dict | None,
    deep: dict | None,
) -> dict[str, Any]:
    """Is the profit real?

    Inputs: FCF vs net profit gap; FCF negative streak; debtor days trend;
    dividend coverage. agg = min_drag — one bad input (e.g. FCF negative streak)
    is not compensable.
    """
    f = fundamentals or {}
    d = deep or {}
    annual = d.get("annual") or []

    net_profit = _f((annual[0] or {}).get("net_income")) if annual else None
    fcf = _f(d.get("fcf"))
    streak = d.get("fcf_negative_streak")
    streak = int(streak) if isinstance(streak, (int, float)) else None
    debtor_days_now = _f(d.get("debtor_days"))
    debtor_days_hist = d.get("debtor_days_history") or []
    debtor_days_prev = _f(debtor_days_hist[-1]) if debtor_days_hist else None

    div_yield = _f(f.get("dividend_yield"))
    price = _f(f.get("price")) or _f(d.get("price"))
    eps_ttm = _f(f.get("eps_ttm")) or _f(d.get("eps_ttm"))

    parts: list[tuple[str, int | None, str]] = []
    if fcf is not None and net_profit not in (None, 0):
        gap = round((fcf - net_profit) / abs(net_profit) * 100, 1)
        parts.append(
            (
                "fcf_profit_gap_pct",
                _curve(gap, _ANCHORS["fcf_profit_gap_pct"], False),
                f"FCF {fcf:,.0f} vs net profit {net_profit:,.0f} ({gap:+.1f}%)",
            )
        )
    if streak is not None:
        parts.append(
            ("fcf_negative_streak", _curve(streak, _ANCHORS["fcf_negative_streak"], True), f"FCF negative {streak}y")
        )
    if debtor_days_now is not None and debtor_days_prev is not None:
        chg = round(debtor_days_now - debtor_days_prev, 1)
        parts.append(
            (
                "debtor_days_change_pp",
                _curve(chg, _ANCHORS["debtor_days_change_pp"], True),
                f"debtor days {debtor_days_prev:.0f} -> {debtor_days_now:.0f} ({chg:+.1f})",
            )
        )
    if div_yield is not None and price and eps_ttm:
        coverage = round(div_yield * price / eps_ttm * 100, 1)
        parts.append(
            ("div_coverage_pct", _curve(coverage, _ANCHORS["div_coverage_pct"], False), f"dividend coverage {coverage:.0f}% of EPS")
        )

    return _axis("earnings_quality", "Earnings Quality", parts, agg="min_drag")


def _score_capital_allocation(
    fundamentals: dict | None,
    deep: dict | None,
) -> dict[str, Any]:
    """Where is money deployed?

    Inputs: reinvestment rate (capex / depreciation, moderate = best); ROCE trend.
    agg = mean. capex/depreciation isn't always resolvable from `derive_fundamentals`;
    if missing, that sub-score is skipped and the axis reports it in `missing`.
    """
    d = deep or {}
    f = fundamentals or {}

    roce = _f(d.get("roce"))
    roce_prev = _f(d.get("roce_prev"))

    parts: list[tuple[str, int | None, str]] = []
    # Reinvestment rate — capex / depreciation. Not directly exposed by
    # derive_fundamentals today; only score when both resolve.
    capex = _f(d.get("capex"))
    depreciation = _f(d.get("depreciation"))
    if capex is not None and depreciation not in (None, 0):
        rate = round(capex / depreciation * 100, 1)
        parts.append(
            ("reinvestment_rate", _curve(rate, _ANCHORS["reinvestment_rate"], False), f"reinvestment {rate:.0f}% of depreciation")
        )
    if roce is not None and roce_prev is not None:
        trend = round(roce - roce_prev, 2)
        parts.append(
            ("roce_trend_pp", _curve(trend, _ANCHORS["roce_trend_pp"], False), f"ROCE {trend:+.2f}pp YoY")
        )

    return _axis("capital_allocation", "Capital Allocation", parts, agg="mean")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def assess(
    symbol: str,
    fundamentals: dict | None = None,
    deep: dict | None = None,
    closes: Any | None = None,
) -> dict[str, Any]:
    """Assess one symbol across the four direction axes.

    Returns:
        {
            "symbol": str,
            "axes": {name: {axis, label, score, verdict, drivers, missing,
                              n_used, n_possible}},
            "direction_word": str | None,   # IMPROVING / STABLE / DETERIORATING
            "direction_score": int | None,   # mean of axes that scored
            "coverage": {have, total, missing},
        }

    No network. Each axis degrades to score=None when its inputs are missing;
    missing is never scored 50.
    """
    axes = {
        "trajectory": _score_trajectory(fundamentals, deep),
        "valuation_vs_history": _score_valuation_vs_history(fundamentals, deep, closes),
        "earnings_quality": _score_earnings_quality(fundamentals, deep),
        "capital_allocation": _score_capital_allocation(fundamentals, deep),
    }

    scores = [a["score"] for a in axes.values() if a["score"] is not None]
    direction_score = round(sum(scores) / len(scores)) if scores else None
    direction_word = _direction_word(direction_score)

    have = sum(a["n_used"] for a in axes.values())
    total = sum(a["n_possible"] for a in axes.values())
    missing = sorted({m for a in axes.values() for m in a["missing"]})

    return {
        "symbol": symbol,
        "axes": axes,
        "direction_word": direction_word,
        "direction_score": direction_score,
        "coverage": {"have": have, "total": total, "missing": missing},
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _fmt(v: Any, nd: int = 1) -> str:
    return "-" if v is None else f"{float(v):.{nd}f}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Business direction panel — where is the business heading?")
    ap.add_argument("symbols", nargs="*", help="ticker(s) to assess")
    ap.add_argument("--json", metavar="PATH", help="write full assessment as JSON")
    args = ap.parse_args(argv)

    if not args.symbols:
        ap.print_help()
        return 1

    import fundamentals_deep as fd
    import council

    results = []
    for sym in args.symbols:
        try:
            deep = fd.derive_fundamentals(sym)
        except Exception as exc:  # noqa: BLE001
            print(f"{sym}: derive failed — {exc}", file=sys.stderr)
            continue
        if not deep or not deep.get("available"):
            print(f"{sym}: no statements available", file=sys.stderr)
            continue
        fundamentals = council.fetch_fundamentals(sym)
        res = assess(sym, fundamentals=fundamentals, deep=deep)
        results.append(res)
        dw = res["direction_word"] or "DATA N/A"
        ds = _fmt(res["direction_score"])
        print(f"{sym}: {dw} (score {ds})  "
              f"coverage {res['coverage']['have']}/{res['coverage']['total']}")
        for name, a in res["axes"].items():
            s = _fmt(a["score"])
            print(f"  {a['label']:<22} {s:>4}  {a['verdict'] or 'DATA N/A':<12}  {a['drivers']}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2, default=str)
        print(f"\nWrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

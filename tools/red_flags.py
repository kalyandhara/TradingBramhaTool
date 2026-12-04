"""FR-4 — red-flag aggregation with three-state rendering.

The point of this module is the third state.

A checklist that shows only ✅ and 🚩 is dishonest, because most of the classic
governance red flags — auditor qualifications, related-party transactions,
revenue concentration — live in annual-report *prose* that this stack has no
source for. A page that silently omits them reads as "we looked and it was
clean". So every check reports one of:

    FLAG        we checked, and it is bad
    CLEAN       we checked, and it is fine
    NOT_CHECKED we have no source — this is NOT a pass

and `no_critical_flags()` deliberately refuses to return True unless the
critical checks were actually performed. "No red flags found" and "we did not
look" must never render the same way.

Sources, and what each one costs
--------------------------------
* Working-capital trends and the free-cash-flow streak come from the FR-1
  statement layer — free, no login, already fetched.
* Promoter holding and pledge live on screener.in and need a `sessionid`
  cookie, which this machine has historically found flaky. Without one they
  report NOT_CHECKED rather than disappearing, so the reader can see there is
  an unchecked governance surface rather than assuming there is not.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import portfolio_db as db

FLAG = "FLAG"
CLEAN = "CLEAN"
NOT_CHECKED = "NOT_CHECKED"

CRITICAL = "critical"
WATCH = "watch"

# A trend flag needs at least this many yearly observations. yfinance returns
# four or five annual columns for most NSE names, so two points is common and
# two points is not a trend.
_MIN_TREND_POINTS = 3

# Percentage deterioration that counts as a trend...
_TREND_RISE_PCT = 30.0
# ...but only once the absolute level is high enough to matter. Debtor days
# going 4 -> 7 is +75% and means nothing; these floors stop arithmetic from
# manufacturing alarm on companies that collect cash quickly.
_DEBTOR_DAYS_FLOOR = 45.0
_WC_DAYS_FLOOR = 120.0

# Promoter stake falling by more than this over the observed window is the
# classic "insiders are leaving" signal.
_PROMOTER_DROP_PP = 2.0
#: Quarters the promoter-stake comparison spans (B-34r3, 2026-09-05).
#:
#: Both promoter checks used to compare the OLDEST cached quarter against the
#: newest, so the window grew with the cache and the same threshold silently got
#: easier to trip. Measured in the Hidden Treasures backtest: the veto rate went
#: 3% -> 28% across 2024-12 .. 2026-06 with no change in behaviour by the
#: companies, purely because later evaluations had more quarters behind them.
#:
#: A -2pp drop spread over eight quarters is not the same evidence as -2pp in
#: one year, and an unbounded window cannot tell them apart. Four quarters makes
#: the threshold mean something a person can state: "promoter stake fell 2pp or
#: more over the last year". Shorter series are still used, and the detail text
#: always names the span actually compared so the reader is never guessing.
_PROMOTER_WINDOW_Q = 4
# Pledged promoter shares above this are a financing-stress signal.
_PLEDGE_PCT_MAX = 5.0


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _mk(key: str, label: str, state: str, severity: str,
        detail: str, source: str) -> dict[str, Any]:
    return {"key": key, "label": label, "state": state,
            "severity": severity, "detail": detail, "source": source}


# ──────────────────────────────────────────────────────────────────────────────
# B-191 — flag lifecycle persistence
# ──────────────────────────────────────────────────────────────────────────────

#: Quarters count as momentum rather than exact months: a flag that was FLAG
#: two quarters ago and CLEAN now is "resolved"; FLAG→WATCH→FLAG over three
#: evaluations is "worsening"; FLAG→FLAG→FLAG is "stable".
_MOMENTUM_WINDOW = 3

_CLEAN_STATES = {CLEAN}
_NONCLEAN_STATES = {FLAG, NOT_CHECKED}


def _quarter_of(when: str | date | None) -> str | None:
    """Calendar quarter label 'YYYY-QN' for an evaluation date."""
    if when is None:
        return None
    d = when if isinstance(when, date) else date.fromisoformat(str(when)[:10])
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def _lifecycle(key: str, state: str, history: list[dict],
               run_date: str) -> dict[str, str | int | None]:
    """Compute B-191 lifecycle fields for one flag evaluation.

    `history` is past evaluations for this (symbol, flag_key), newest first,
    excluding the current evaluation. Returns {first_seen, duration_q, momentum,
    resolved}.
    """
    now_q = _quarter_of(run_date)
    nonclean = [h for h in history if h["state"] in _NONCLEAN_STATES]
    first_seen = nonclean[-1]["run_date"] if nonclean else None

    duration_q = None
    if first_seen is not None and now_q is not None:
        y1, q1 = int(first_seen[:4]), int(first_seen[-1])
        y2, q2 = int(now_q[:4]), int(now_q[-1])
        duration_q = (y2 - y1) * 4 + (q2 - q1)

    # Momentum from the last _MOMENTUM_WINDOW non-clean→any transitions.
    states = [h["state"] for h in history[:_MOMENTUM_WINDOW]]
    momentum = "stable"
    if len(states) >= 2:
        if states[0] == CLEAN and states[-1] in _NONCLEAN_STATES:
            momentum = "worsening"
        elif states[0] in _NONCLEAN_STATES and states[-1] == CLEAN:
            momentum = "improving"
        elif state == FLAG and states[-1] == CLEAN:
            momentum = "improving"
        elif state == CLEAN and states[-1] == FLAG:
            momentum = "worsening"

    resolved = 1 if (state == CLEAN and any(h["state"] == FLAG
                                             for h in history)) else 0

    return {"first_seen": first_seen, "duration_q": duration_q,
            "momentum": momentum, "resolved": resolved}


def _flag_with_lifecycle(key: str, label: str, state: str, severity: str,
                         detail: str, source: str, history: list[dict],
                         run_date: str) -> dict[str, Any]:
    """Build a flag dict with B-191 lifecycle fields attached."""
    f = _mk(key, label, state, severity, detail, source)
    f.update(_lifecycle(key, state, history, run_date))
    return f


def _persist(symbol: str, flags: list[dict], run_date: str) -> None:
    """Persist one quarter's flag evaluations to red_flag_eval."""
    rows = []
    for f in flags:
        rows.append({
            "symbol": symbol,
            "flag_key": f["key"],
            "label": f["label"],
            "state": f["state"],
            "severity": f["severity"],
            "source": f["source"],
            "detail": f.get("detail", ""),
            "first_seen": f.get("first_seen"),
            "duration_q": f.get("duration_q"),
            "momentum": f.get("momentum"),
            "resolved": f.get("resolved", 0),
        })
    try:
        db.save_red_flag_eval(rows, run_date)
    except Exception:
        # Persistence is additive — never let a DB failure break the read path.
        import logging
        logging.getLogger(__name__).exception("red_flag_eval persist failed")


# ──────────────────────────────────────────────────────────────────────────────
# Statement-based checks (free)
# ──────────────────────────────────────────────────────────────────────────────
def _check_fcf(deep: dict) -> dict[str, Any]:
    hist = deep.get("fcf_history") or []
    if not hist or all(v is None for v in hist):
        return _mk("negative_fcf", "Negative free cash flow", NOT_CHECKED, CRITICAL,
                   "No cash-flow statement returned for this symbol.", "yfinance")
    streak = int(deep.get("fcf_negative_streak") or 0)
    latest = deep.get("fcf")
    if streak >= 2:
        return _mk("negative_fcf", "Negative free cash flow", FLAG, CRITICAL,
                   f"{streak} consecutive years of negative FCF. The business has "
                   f"not funded itself from operations over that span.", "yfinance")
    if streak == 1:
        return _mk("negative_fcf", "Negative free cash flow", FLAG, WATCH,
                   "Most recent year had negative FCF; one year alone can be a "
                   "capex cycle rather than a problem.", "yfinance")
    return _mk("negative_fcf", "Negative free cash flow", CLEAN, CRITICAL,
               "Latest FCF positive"
               + (f" (₹{latest/1e7:,.0f} Cr)" if latest is not None else "") + ".",
               "yfinance")


def _check_days_trend(deep: dict, key: str, label: str, hist_key: str,
                      floor: float, severity: str, what: str) -> dict[str, Any]:
    hist = [v for v in (deep.get(hist_key) or []) if v is not None]
    if len(hist) < _MIN_TREND_POINTS:
        return _mk(key, label, NOT_CHECKED, severity,
                   f"Only {len(hist)} yearly observation(s) available — a trend "
                   f"needs at least {_MIN_TREND_POINTS}.", "yfinance")
    latest, oldest = hist[0], hist[-1]          # history is newest-first
    if oldest <= 0:
        return _mk(key, label, NOT_CHECKED, severity,
                   "Earliest observation is not positive, so a % change is undefined.",
                   "yfinance")
    change = (latest / oldest - 1) * 100
    span = len(hist)
    if change >= _TREND_RISE_PCT and latest >= floor:
        return _mk(key, label, FLAG, severity,
                   f"{what} rose {change:+.0f}% over {span} years "
                   f"({oldest:.0f}d → {latest:.0f}d).", "yfinance")
    if change >= _TREND_RISE_PCT:
        return _mk(key, label, CLEAN, severity,
                   f"{what} rose {change:+.0f}% ({oldest:.0f}d → {latest:.0f}d) but "
                   f"stays below the {floor:.0f}d level where it starts to matter.",
                   "yfinance")
    return _mk(key, label, CLEAN, severity,
               f"{what} {change:+.0f}% over {span} years "
               f"({oldest:.0f}d → {latest:.0f}d).", "yfinance")


# ──────────────────────────────────────────────────────────────────────────────
# B-192 — cash and accrual forensics (from sources/Web-Flagium-Structural-Risk-
# Attribution). Thresholds are accounting conventions, NOT measured on this desk
# (B-193 is the study that would measure them), so every one is a WATCH, never
# CRITICAL. Each check states its sign explicitly: Flagium's inventory flag fired
# on inventory FALLING faster than sales, and the tests pin the right direction.
# ──────────────────────────────────────────────────────────────────────────────
_CFO_PAT_MIN = 0.5          # under half of reported profit arrived as cash
_CFO_PAT_MIN_YEARS = 3      # one or two years is a working-capital swing
_ACCRUAL_MAX_PCT = 10.0     # (PAT - OCF) / avg assets, latest year
_INVENTORY_DAYS_FLOOR = 90.0


def _check_cash_conversion(deep: dict) -> dict[str, Any]:
    key, label = "cash_conversion", "Profit not turning into cash (CFO/PAT)"
    ratio, years = _f(deep.get("cfo_pat_ratio")), int(deep.get("cfo_pat_years") or 0)
    if ratio is None and years >= _CFO_PAT_MIN_YEARS:
        return _mk(key, label, NOT_CHECKED, WATCH,
                   f"Profit summed over {years} years was a loss, so cash conversion of "
                   f"profit is undefined.", "yfinance")
    if ratio is None or years < _CFO_PAT_MIN_YEARS:
        return _mk(key, label, NOT_CHECKED, WATCH,
                   f"Need operating cash flow and profit for {_CFO_PAT_MIN_YEARS}+ matched "
                   f"years with positive total profit; have {years}.", "yfinance")
    if ratio < _CFO_PAT_MIN:
        return _mk(key, label, FLAG, WATCH,
                   f"Operating cash flow was {ratio:.2f}x reported profit over {years} years: "
                   f"less than half the profit arrived as cash. (Convention, unmeasured here.)",
                   "yfinance")
    return _mk(key, label, CLEAN, WATCH,
               f"Operating cash flow {ratio:.2f}x reported profit over {years} years.", "yfinance")


def _check_accruals(deep: dict) -> dict[str, Any]:
    key, label = "accrual_ratio", "High accruals (profit ahead of cash)"
    a = _f(deep.get("accrual_ratio"))
    if a is None:
        return _mk(key, label, NOT_CHECKED, WATCH,
                   "Needs profit, operating cash flow and two years of total assets "
                   "for the same fiscal year.", "yfinance")
    if a > _ACCRUAL_MAX_PCT:
        return _mk(key, label, FLAG, WATCH,
                   f"Profit exceeded operating cash flow by {a:.1f}% of average assets in the "
                   f"latest year (above {_ACCRUAL_MAX_PCT:.0f}%). (Convention, unmeasured here.)",
                   "yfinance")
    side = ("cash ran ahead of profit" if a < 0 else "profit ran ahead of cash")
    return _mk(key, label, CLEAN, WATCH,
               f"Accruals {a:+.1f}% of average assets in the latest year ({side}).", "yfinance")


# Equity dilution over the observed window — "constant equity dilution" is on the
# governance checklist. A QIP for real growth is legitimate, so moderate dilution
# is a WATCH (caveat), and only egregious issuance is CRITICAL.
_DILUTION_WATCH_PCT = 15.0
_DILUTION_CRITICAL_PCT = 50.0


def _check_dilution(deep: dict) -> dict[str, Any]:
    key, label = "equity_dilution", "Equity dilution (share count)"
    hist = [v for v in (deep.get("shares_history") or []) if v is not None and v > 0]
    d = deep.get("dilution_pct")
    if d is None or len(hist) < _MIN_TREND_POINTS:
        return _mk(key, label, NOT_CHECKED, WATCH,
                   f"Only {len(hist)} yearly share-count observation(s) — need "
                   f"{_MIN_TREND_POINTS} for a trend.", "yfinance")
    span = len(hist)
    if d >= _DILUTION_CRITICAL_PCT:
        return _mk(key, label, FLAG, CRITICAL,
                   f"Share count up {d:+.0f}% over {span} years — heavy dilution.",
                   "yfinance")
    if d >= _DILUTION_WATCH_PCT:
        return _mk(key, label, FLAG, WATCH,
                   f"Share count up {d:+.0f}% over {span} years — dilution to watch "
                   f"(may be growth funding).", "yfinance")
    if d <= -5.0:
        return _mk(key, label, CLEAN, WATCH,
                   f"Share count down {d:+.0f}% over {span} years — net buyback.", "yfinance")
    return _mk(key, label, CLEAN, WATCH,
               f"Share count {d:+.0f}% over {span} years — no material dilution.", "yfinance")


# ──────────────────────────────────────────────────────────────────────────────
# screener.in checks (need a sessionid cookie)
# ──────────────────────────────────────────────────────────────────────────────
def _screener_holdings(symbol: str, sessionid: str | None) -> dict[str, Any] | None:
    """Promoter + pledge rows from the screener.in company page.

    Returns None when there is no session or the fetch fails, which the callers
    turn into NOT_CHECKED. Never raises into the page.
    """
    if not sessionid:
        return None
    try:
        import screener_scraper as ss
        session = ss._session(sessionid)
        soup = ss.fetch_company_page(session, symbol.upper())
        if soup is None:
            return None
        return {
            "promoter": ss._parse_quarterly_holding(soup, "Promoter"),
            "pledge":   ss._parse_quarterly_holding(soup, "Pledged"),
        }
    except Exception:
        return None


def _check_promoter_holding_nse(series: list | None) -> dict[str, Any] | None:
    """Promoter-stake verdict from the FREE, official NSE shareholding filings.

    `series` is [(period_label, promoter_pct), ...] ordered oldest→newest, built
    by the caller from ownership_cache / nse_shareholding_fetch — no screener.in
    cookie involved. Returns None when fewer than two quarters are available, so
    the caller can fall back to the screener.in path (and then to NOT_CHECKED).
    """
    pts = [(p, _f(v)) for p, v in (series or []) if _f(v) is not None]
    if len(pts) < 2:
        return None
    # B-34r3: compare over a BOUNDED trailing window, not the whole cache.
    pts = pts[-_PROMOTER_WINDOW_Q:]
    key, label = "promoter_holding", "Promoter stake reduction"
    oldest, latest = pts[0][1], pts[-1][1]
    delta = latest - oldest
    n = len(pts)
    if delta <= -_PROMOTER_DROP_PP:
        return _mk(key, label, FLAG, CRITICAL,
                   f"Promoter holding fell {abs(delta):.2f}pp over the last {n} "
                   f"NSE-filed quarters ({oldest:.2f}% → {latest:.2f}%).", "NSE")
    return _mk(key, label, CLEAN, CRITICAL,
               f"Promoter holding {latest:.2f}% ({delta:+.2f}pp over the last {n} "
               f"NSE-filed quarters).", "NSE")


def _check_promoter_holding(holdings: dict | None) -> dict[str, Any]:
    key, label = "promoter_holding", "Promoter stake reduction"
    if not holdings or not holdings.get("promoter"):
        return _mk(key, label, NOT_CHECKED, CRITICAL,
                   "Needs a screener.in session cookie; none available, so promoter "
                   "holding was not read. This is not a clean bill of health.",
                   "screener.in")
    series = holdings["promoter"]
    # Same bounded window as the NSE path (B-34r3) - the screener.in series has
    # the identical drift problem, and the two must not disagree about what a
    # promoter-stake flag means depending on which source answered.
    quarters = list(series.keys())[-_PROMOTER_WINDOW_Q:]
    latest, oldest = series[quarters[-1]], series[quarters[0]]
    delta = latest - oldest
    n = len(quarters)
    if delta <= -_PROMOTER_DROP_PP:
        return _mk(key, label, FLAG, CRITICAL,
                   f"Promoter holding fell {abs(delta):.2f}pp over the last {n} "
                   f"reported quarters ({oldest:.2f}% → {latest:.2f}%).", "screener.in")
    return _mk(key, label, CLEAN, CRITICAL,
               f"Promoter holding {latest:.2f}% ({delta:+.2f}pp over the last {n} "
               f"reported quarters).", "screener.in")


def _check_promoter_pledge_nse(pledge: tuple | None) -> dict[str, Any] | None:
    """Promoter-pledge verdict from FREE NSE encumbrance data (no cookie).

    `pledge` is (pct, as_of) where pct is pledged shares as a % of promoter
    holding. Returns None when unavailable so the caller falls back to
    screener.in, then to NOT_CHECKED. A genuine 0.00% here IS a checked-clean
    result (unlike an absent screener row, which must never read as zero).
    """
    if not pledge:
        return None
    pct, as_of = pledge
    pct = _f(pct)
    if pct is None:
        return None
    key, label = "promoter_pledge", "Promoter share pledging"
    asof = f" (as of {as_of})" if as_of else ""
    if pct > _PLEDGE_PCT_MAX:
        return _mk(key, label, FLAG, CRITICAL,
                   f"{pct:.2f}% of promoter holding is pledged{asof} (above the "
                   f"{_PLEDGE_PCT_MAX:.0f}% comfort line).", "NSE")
    return _mk(key, label, CLEAN, CRITICAL, f"{pct:.2f}% pledged{asof}.", "NSE")


def _check_promoter_pledge(holdings: dict | None) -> dict[str, Any]:
    key, label = "promoter_pledge", "Promoter share pledging"
    if holdings is None:
        return _mk(key, label, NOT_CHECKED, CRITICAL,
                   "Needs a screener.in session cookie; none available. Never read "
                   "an absent pledge row as 0% pledged.", "screener.in")
    series = holdings.get("pledge") or {}
    if not series:
        return _mk(key, label, NOT_CHECKED, CRITICAL,
                   "Company page carried no pledged-percentage row. Absent is not "
                   "the same as zero.", "screener.in")
    latest = series[list(series.keys())[-1]]
    if latest > _PLEDGE_PCT_MAX:
        return _mk(key, label, FLAG, CRITICAL,
                   f"{latest:.2f}% of promoter holding is pledged (above the "
                   f"{_PLEDGE_PCT_MAX:.0f}% comfort line).", "screener.in")
    return _mk(key, label, CLEAN, CRITICAL,
               f"{latest:.2f}% pledged.", "screener.in")


# ──────────────────────────────────────────────────────────────────────────────
# Checks with no source at all
# ──────────────────────────────────────────────────────────────────────────────
#: These are the reason this module exists. Each is a genuine red flag that
#: professional analysts check and that we cannot: all three live in
#: annual-report and filing prose, which nothing in this stack parses. They are
#: rendered explicitly as NOT CHECKED so their absence is visible.
_UNSOURCED = (
    ("auditor_qualification", "Auditor qualification / resignation",
     "Lives in the annual report's audit opinion — no machine-readable source here."),
    ("related_party_txns", "Related-party transactions",
     "Disclosed in annual-report schedules; not parsed by this stack."),
    ("revenue_concentration", "Customer / revenue concentration",
     "Disclosed narratively in the annual report; no structured feed."),
)


def evaluate(symbol: str, fundamentals: dict | None, deep: dict | None,
             sessionid: str | None = None,
             promoter_series: list | None = None,
             promoter_pledge: tuple | None = None,
             auditor_scan: tuple | None = None,
             run_date: str | None = None) -> dict[str, Any]:
    """Run every red-flag check and return them with a three-state summary.

    `promoter_series` (optional) is the free NSE promoter-holding history
    [(period, pct), ...] oldest→newest. When it has >=2 quarters the promoter
    stake is checked from it with NO screener.in cookie; otherwise the check
    falls back to screener holdings, then to NOT_CHECKED.

    `run_date` (optional) is the evaluation date for B-191 lifecycle tracking,
    ISO format. Defaults to today's date — the Stock Analyzer page renders the
    current quarter, and a stored run re-uses its own run_date.
    """
    run_date = run_date or date.today().isoformat()
    deep = deep or {}
    holdings = _screener_holdings(symbol, sessionid)

    # Load prior evaluation history once — all flags for this symbol share it.
    history = db.get_red_flag_history(symbol)
    per_key_history: dict[str, list[dict]] = {}
    for h in history:
        per_key_history.setdefault(h["flag_key"], []).append(h)

    base_flags = [
        _check_fcf(deep),
        _check_dilution(deep),
        _check_days_trend(deep, "debtor_days_trend", "Rising debtor days",
                          "debtor_days_history", _DEBTOR_DAYS_FLOOR, WATCH,
                          "Receivable days"),
        _check_days_trend(deep, "wc_days_trend", "Rising working-capital days",
                          "wc_days_history", _WC_DAYS_FLOOR, WATCH,
                          "Working-capital days"),
        _check_days_trend(deep, "inventory_days_trend", "Rising inventory days",
                          "inventory_days_history", _INVENTORY_DAYS_FLOOR, WATCH,
                          "Inventory days"),
        _check_cash_conversion(deep),
        _check_accruals(deep),
        _check_promoter_holding_nse(promoter_series) or _check_promoter_holding(holdings),
        _check_promoter_pledge_nse(promoter_pledge) or _check_promoter_pledge(holdings),
    ]
    flags = [_flag_with_lifecycle(f["key"], f["label"], f["state"], f["severity"],
                                  f["detail"], f["source"],
                                  per_key_history.get(f["key"], []), run_date)
             for f in base_flags]
    for k, lbl, why in _UNSOURCED:
        if k == "auditor_qualification" and auditor_scan:
            a_state, a_detail, a_asof = auditor_scan
            flags.append(_flag_with_lifecycle(k, lbl, a_state, CRITICAL,
                                              a_detail + (f" (as of {a_asof})" if a_asof else ""),
                                              "NSE announcements",
                                              per_key_history.get(k, []), run_date))
        else:
            flags.append(_flag_with_lifecycle(k, lbl, NOT_CHECKED, CRITICAL, why,
                                              "no source",
                                              per_key_history.get(k, []), run_date))

    counts = {
        "flagged":     sum(1 for f in flags if f["state"] == FLAG),
        "clean":       sum(1 for f in flags if f["state"] == CLEAN),
        "not_checked": sum(1 for f in flags if f["state"] == NOT_CHECKED),
        "critical_flagged": sum(1 for f in flags
                                if f["state"] == FLAG and f["severity"] == CRITICAL),
    }
    result = {"symbol": symbol.upper(), "flags": flags, "counts": counts,
              "no_critical_flags": no_critical_flags(flags)}
    _persist(symbol, flags, run_date)
    return result


def no_critical_flags(flags: list[dict]) -> bool:
    """True only when every CRITICAL check actually ran and came back clean.

    The source mockup shows a green "✅ No Critical Red Flags" panel. That panel
    is a lie whenever an unchecked governance item exists, so this returns False
    if any critical check is NOT_CHECKED — and because the three unsourced items
    are always critical and always unchecked, it currently returns False for
    every symbol. That is the correct answer, not a bug: this stack cannot
    clear a company of auditor or related-party risk.
    """
    criticals = [f for f in flags if f["severity"] == CRITICAL]
    return bool(criticals) and all(f["state"] == CLEAN for f in criticals)


if __name__ == "__main__":   # py -3 tools/red_flags.py ITC MAPMYINDIA
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import fundamentals_deep as fdeep
    import stock_council as council
    try:
        import browser_cookie_helper as bch
        sid, _browser = bch.get_screener_sessionid()
    except Exception:
        sid = None
    print("screener.in session:", "found" if sid else "NOT available")
    for s in (sys.argv[1:] or ["ITC"]):
        res = evaluate(s, council.fetch_fundamentals(s), fdeep.derive_fundamentals(s), sid)
        print(f"\n=== {s} ===  {res['counts']}")
        for f in res["flags"]:
            print(f"  [{f['state']:<11}] {f['severity']:<8} {f['label']:<38} {f['detail']}")
        print("  no_critical_flags:", res["no_critical_flags"])

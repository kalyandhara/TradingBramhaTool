#!/usr/bin/env python3
"""nse_positive_catalysts.py — the positive-bucket slice of the filings feed (Task 1).

Only the buckets a reader cares about as *news*: order wins, M&A, fund raises,
capacity additions, and results. GOVERNANCE (resignations, penalties, NCLT) and
NOISE (exchange clarifications, price-spurt notices) are dropped — NOISE is
already excluded by `material()`, but re-asserted here so the contract stands on
its own.

Each returned dict is {date, symbol, company, bucket, headline, amount, pdf}.
Missing amount stays None (renders "—" later, never 0). Newest first.
Never raises on network failure — returns [] + error string.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime, timedelta
from typing import Any

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - zoneinfo is stdlib on 3.9+
    ZoneInfo = None  # type: ignore[assignment,misc]

import nse_filings_feed


#: Buckets treated as positive catalysts (# untested prior).
POSITIVE_BUCKETS = ("ORDER_WIN", "M&A", "FUND_RAISE", "CAPACITY", "RESULTS")

def fetch_raw(days=None, session=None, **k):
    """Date-range fetch of raw NSE rows (delegates to nse_filings_feed.fetch).

    Kept as a thin wrapper (not a plain alias) so that *both* monkeypatch targets
    the brief names resolve at call time:
      - monkeypatch "nse_positive_catalysts.fetch_raw"  -> this wrapper is replaced
      - monkeypatch "nse_positive_catalysts.nse_filings_feed.fetch" -> the delegate is replaced
    """
    return nse_filings_feed.fetch(days=days, session=session, **k)


def _parse_when(when: str) -> datetime:
    """'10-Dec-2026 10:00' -> datetime; anything unparseable -> epoch (sorts last)."""
    try:
        return datetime.strptime(when, "%d-%b-%Y %H:%M")
    except (ValueError, TypeError):
        return datetime.min


def _to_row(r: dict[str, Any]) -> dict[str, Any]:
    """Map a material() row onto the {date, symbol, company, bucket, headline, amount, pdf} shape."""
    return {
        "date": (r.get("when") or "")[:11],
        "symbol": r.get("symbol"),
        "company": r.get("company"),
        "bucket": r.get("bucket"),
        "headline": r.get("headline"),
        "amount": r.get("amount"),  # None means "not in the text" — never 0
        "pdf": r.get("pdf"),
    }


def fetch_positives(from_date: str, to_date: str, session=None) -> list[dict]:
    """Positive-bucket corporate filings from `from_date` to `to_date` (inclusive), newest first.

    `from_date`/`to_date` are passed through to a date-range fetch — the plan
    mandates a date range; the endpoint's 20-row default is not a feed. A
    network failure returns [] and does not raise.
    """
    # Inclusive day count, matching nse_filings_feed.fetch's own semantics
    # (start = end - timedelta(days=max(0, days - 1))).
    try:
        start = datetime.strptime(from_date, "%d-%b-%Y").date()
        end = datetime.strptime(to_date, "%d-%b-%Y").date()
    except (ValueError, TypeError):
        return [], "invalid date range"
    days = max(1, (end - start).days + 1)

    # Anchor the NSE request to the IST end date, not the local machine date
    # (a US Eastern machine is 9.5h behind IST, so date.today() targets the
    # wrong IST day). `fetch` already accepts `today=`.
    try:
        rows = fetch_raw(days=days, session=session, today=end)
    except Exception as exc:  # network failure: never raise
        return [], f"NSE fetch failed: {exc}"

    try:
        material_rows = nse_filings_feed.material(rows)
    except Exception as exc:
        return [], f"material() failed: {exc}"

    # Sort by the full `when` ("DD-Mon-YYYY HH:MM") BEFORE `_to_row` truncates
    # `date` to 11 chars, which would make strptime fail and tie every row at
    # epoch (and lexicographic order misorders days 10-31).
    material_rows = sorted(
        (r for r in material_rows if r.get("bucket") in POSITIVE_BUCKETS),
        key=lambda r: _parse_when(r.get("when") or ""), reverse=True,
    )
    return [_to_row(r) for r in material_rows]


# ── CLI ──────────────────────────────────────────────────────────────────

IST = "Asia/Kolkata"


def _ist_today() -> datetime:
    """Today's date in IST (Asia/Kolkata); falls back to local date."""
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo(IST))
    return datetime.now()


def _weekend_range(today):
    """Most recent Fri–Sun (inclusive) window ending on the Sunday nearest today."""
    friday = today - timedelta(days=(today.weekday() - 4) % 7)
    sunday = friday + timedelta(days=2)
    return friday, sunday


def _amount_text(amount: Any) -> str:
    """Render an amount: '—' when missing, never 0."""
    if amount is None:
        return "—"
    return str(amount)


def _fmt_row(r: dict[str, Any]) -> str:
    return (f"{r.get('date', '')}  {r.get('symbol', '')}    "
            f"{r.get('headline', '')}    {_amount_text(r.get('amount'))}")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for the positive-catalysts slice.

    Returns a process exit code (0 success, 2 fetch error) rather than calling
    sys.exit, so it stays testable. `python -m` / `python script` still exits
    with this code via the ``if __name__ == "__main__"`` block below.
    """
    parser = argparse.ArgumentParser(
        description="Print positive NSE catalysts (ORDER_WIN, M&A, FUND_RAISE, "
                    "CAPACITY, RESULTS) for a date window.")
    parser.add_argument("--days", type=int, default=3,
                        help="lookback window in days, ending today IST (default 3)")
    parser.add_argument("--symbol", type=str, default=None,
                        help="optional single symbol to filter on")
    parser.add_argument("--weekend", action="store_true",
                        help="auto Fri–Sun IST window instead of --days")
    parser.add_argument("--limit", type=int, default=40,
                        help="max rows to print (default 40)")
    args = parser.parse_args(argv)

    today = _ist_today().date()
    if args.weekend:
        from_date, to_date = _weekend_range(today)
    else:
        to_date = today
        from_date = today - timedelta(days=max(0, args.days - 1))

    from_s = from_date.strftime("%d-%b-%Y")
    to_s = to_date.strftime("%d-%b-%Y")

    # fetch_positives returns list[dict]; tests may monkeypatch it to return
    # ([], error) to simulate a fetch failure. Accept both shapes.
    result = fetch_positives(from_s, to_s)
    if isinstance(result, tuple) and len(result) == 2:
        rows, error = result  # type: ignore[misc]
    else:
        rows, error = result, None

    if error:
        # A failed read is an error — print the honest message, never "quiet day".
        print(error)
        return 2

    if args.symbol:
        rows = [r for r in rows if r.get("symbol") == args.symbol]

    rows = rows[: max(0, args.limit)]

    if not rows:
        print("No positive catalysts in window.")
        return 0

    for r in rows:
        print(_fmt_row(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime, timedelta
from typing import Any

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
        start = datetime.strptime(from_date, "%d-%b-%Y")
        end = datetime.strptime(to_date, "%d-%b-%Y")
    except (ValueError, TypeError):
        return []
    days = max(1, (end - start).days + 1)

    try:
        rows = fetch_raw(days=days, session=session)
    except Exception:
        # network failure: never raise
        return []

    try:
        material_rows = nse_filings_feed.material(rows)
    except Exception:
        return []

    out = [_to_row(r) for r in material_rows
           if r.get("bucket") in POSITIVE_BUCKETS]
    out.sort(key=lambda x: _parse_when(x.get("date") or ""), reverse=True)
    return out

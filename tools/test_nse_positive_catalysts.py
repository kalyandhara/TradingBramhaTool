#!/usr/bin/env python3
"""Tests for nse_positive_catalysts.fetch_positives — Task 1.

Offline: every network dependency is monkeypatched, fixtures only.
    py -3 -m pytest tools/test_nse_positive_catalysts.py -q
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import nse_positive_catalysts as npc  # noqa: E402  (path inserted above)


def _row(symbol, bucket, when, category, text, amount):
    return {
        "symbol": symbol, "bucket": bucket, "when": when,
        "category": category, "text": text, "amount": amount,
    }


# ── Step 1: only positive buckets pass ──────────────────────────────────
def test_only_positive_buckets_pass(monkeypatch):
    rows = [
        _row("A", "ORDER_WIN",  "10-Dec-2026 10:00", "Bagging of order", "won Rs 50 crore order", "₹50 crore"),
        _row("B", "GOVERNANCE", "10-Dec-2026 10:00", "Resignation",     "auditor resigns",          None),
        _row("C", "NOISE",      "10-Dec-2026 10:00", "Clarification",   "price spurt",              None),
    ]
    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", lambda *a, **k: rows)
    out = npc.fetch_positives("10-Dec-2026", "10-Dec-2026")
    assert [r["symbol"] for r in out] == ["A"]


# ── Step 5: date range is mandatory, not the 20-row default ─────────────
def test_fetch_requires_date_range(monkeypatch):
    captured = {}

    def fake_fetch(days=None, session=None, **k):
        captured["days"] = days
        return []

    monkeypatch.setattr("nse_positive_catalysts.nse_filings_feed.fetch", fake_fetch)
    npc.fetch_positives("10-Dec-2026", "11-Dec-2026")
    assert captured["days"] == 2  # inclusive day count, not the default 1


# ── Step 5: missing amount stays None (renders "—" later, never 0) ──────
def test_missing_amount_stays_none(monkeypatch):
    rows = [_row("A", "ORDER_WIN", "10-Dec-2026 10:00",
                 "Bagging of order", "won an order", None)]
    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", lambda *a, **k: rows)
    out = npc.fetch_positives("10-Dec-2026", "10-Dec-2026")
    assert len(out) == 1
    assert out[0]["amount"] is None


# ── Never raises on network failure ─────────────────────────────────────
def test_network_failure_returns_empty_tuple(monkeypatch):
    def boom(*a, **k):
        raise Exception("NSE is down")

    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", boom)
    out = npc.fetch_positives("10-Dec-2026", "10-Dec-2026")
    assert isinstance(out, tuple) and len(out) == 2
    assert out[0] == [] and out[1]  # (rows, error_str), never bare []


# ── Finding 1: NSE fetch window anchored to IST, not local date.today() ──
def test_fetch_anchors_today_to_ist_end_date(monkeypatch):
    from zoneinfo import ZoneInfo
    from datetime import date

    captured = {}

    def fake_fetch(days=None, session=None, today=None, **k):
        captured["days"] = days
        captured["today"] = today
        return []

    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", fake_fetch)
    npc.fetch_positives("05-Dec-2026", "07-Dec-2026")
    assert captured["days"] == 3  # inclusive span
    assert captured["today"] == date(2026, 12, 7)  # IST end date, not local date.today()


# ── Sorting uses full `when` before truncation ───────────────────────────
def test_sort_uses_full_when_not_truncated_date(monkeypatch):
    rows = [
        _row("A", "ORDER_WIN", "9-Dec-2026 10:00",  "Bagging of order", "a", "₹1 crore"),
        _row("B", "ORDER_WIN", "10-Dec-2026 10:00", "Bagging of order", "b", "₹1 crore"),
    ]
    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", lambda *a, **k: rows)
    out = npc.fetch_positives("09-Dec-2026", "10-Dec-2026")
    assert [r["symbol"] for r in out] == ["B", "A"]


# ── Step 1 (Task 2): fetch error prints an honest message, never "quiet day" ─
def test_fetch_error_prints_honest_message(capsys, monkeypatch):
    monkeypatch.setattr("nse_positive_catalysts.fetch_positives",
                        lambda *a, **k: ([], "HTTP 403"))
    assert npc.main(["--days", "1"]) == 2
    out = capsys.readouterr().out
    assert "403" in out or "error" in out.lower()
    assert "quiet day" not in out.lower()

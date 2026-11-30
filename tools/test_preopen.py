"""Tests for preopen — NSE pre-open auction parse, ex-date adjustment, card filter.

Fixture: the real key=ALL payload of 30-Nov-2026, trimmed to 5 items
(ZETWERK gap-up EQ, INTERARCH raw gap-down EQ, hand-made ZEROIEP, AARTIPHARM with
its preOpenMarket block removed, TRANSWORLD in series BE)."""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nse_corp_actions import CorpAction  # noqa: E402
from preopen import AuctionRow, adjust, card_filter, fetch_preopen, parse_preopen  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "preopen_all_sample.json"
UP_SYM, DOWN_SYM, ZERO_SYM, BARE_SYM, BE_SYM = "ZETWERK", "INTERARCH", "ZEROIEP", "AARTIPHARM", "TRANSWORLD"


@pytest.fixture
def sample():
    return json.loads(FIX.read_text(encoding="utf-8"))


def _by(sample):
    return {r.symbol: r for r in parse_preopen(sample)}


def _row(sym, prev, iep, value=2e7, series="EQ"):
    qty = int(value / iep) if iep else 0
    return AuctionRow(symbol=sym, series=series, prev_close=prev, iep=iep,
                      gap_pct=(iep / prev - 1) * 100 if iep and prev else None,
                      final_qty=qty, auction_value=value, buy_qty=1, sell_qty=1,
                      mcap=None, updated_at=datetime(2026, 11, 30, 9, 8, 16))


class _Fake:
    def __init__(self, text):
        self.text = text

    def get(self, *a, **k):
        fake = self

        class R:
            status_code = 200
            text = fake.text

            def raise_for_status(self):
                pass

            def json(self):
                return json.loads(fake.text)
        return R()


def test_parses_every_item_with_a_symbol(sample):
    assert len(parse_preopen(sample)) == 5


def test_gap_is_iep_over_prev_close(sample):
    r = _by(sample)[UP_SYM]
    assert r.gap_pct == pytest.approx((r.iep / r.prev_close - 1) * 100)


def test_auction_value_is_qty_times_iep(sample):
    r = _by(sample)[UP_SYM]
    assert r.auction_value == pytest.approx(r.final_qty * r.iep)


def test_zero_iep_gives_no_gap(sample):
    assert _by(sample)[ZERO_SYM].gap_pct is None


def test_missing_preopen_block_keeps_symbol(sample):
    r = _by(sample)[BARE_SYM]
    assert r.iep is None and r.prev_close is not None


def test_dash_mcap_is_none(sample):
    assert _by(sample)[UP_SYM].mcap is None


def test_updated_at_is_ist_naive(sample):
    r = _by(sample)[UP_SYM]
    assert r.updated_at == datetime(2026, 11, 30, 9, 8, 16) and r.updated_at.tzinfo is None


def test_none_payload_is_empty():
    assert parse_preopen(None) == []


def test_fetch_returns_error_on_non_json():
    rows, err = fetch_preopen("ALL", session=_Fake(text="<html>blocked</html>"))
    assert rows == [] and err


def test_adjust_bonus_turns_artefact_into_real_gap():
    a = adjust([_row("TECHM", prev=1600.0, iep=803.5)],
               {"TECHM": CorpAction("TECHM", ("Bonus 1:1",), 0.5, True)})[0]
    assert a.adj_gap_pct == pytest.approx((803.5 / 800.0 - 1) * 100) and a.ca_flag
    assert a.adj_prev_close == pytest.approx(800.0)


def test_adjust_flag_only_keeps_raw_gap():
    a = adjust([_row("DIVCO", prev=100, iep=97)],
               {"DIVCO": CorpAction("DIVCO", ("Dividend",), None, True)})[0]
    assert a.adj_gap_pct == pytest.approx(-3.0) and a.ca_flag and a.factor is None


def test_adjust_without_action_is_unflagged():
    a = adjust([_row("PLAIN", prev=100, iep=102)], {})[0]
    assert not a.ca_flag and a.adj_gap_pct == pytest.approx(2.0)


def test_at_band():
    assert adjust([_row("B", prev=100, iep=105)], {})[0].at_band
    assert not adjust([_row("N", prev=100, iep=104)], {})[0].at_band


def test_card_filter_value_or_fo():
    rows = adjust([_row("BIG", 100, 103, value=2e7), _row("THIN", 100, 103, value=1e5),
                   _row("FOTHIN", 100, 103, value=1e5)], {})
    assert {a.row.symbol for a in card_filter(rows, fo={"FOTHIN"})} == {"BIG", "FOTHIN"}


def test_card_filter_fo_only():
    rows = adjust([_row("BIG", 100, 103), _row("FO1", 100, 103)], {})
    assert {a.row.symbol for a in card_filter(rows, fo={"FO1"}, fo_only=True)} == {"FO1"}


def test_card_filter_uses_adjusted_gap():
    rows = adjust([_row("TECHM", 1600.0, 803.5)], {"TECHM": CorpAction("TECHM", ("Bonus 1:1",), 0.5, True)})
    assert card_filter(rows, fo={"TECHM"}) == []


def test_card_filter_excludes_be_series(sample):
    assert BE_SYM not in {a.row.symbol for a in card_filter(adjust(parse_preopen(sample), {}), set())}

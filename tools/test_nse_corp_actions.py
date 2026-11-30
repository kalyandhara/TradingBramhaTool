"""Tests for nse_corp_actions — ex-date price factors (pre-open gap adjustment).

Fixture: the real 30-Nov-2026 TECHM (Bonus 1:1) and INTERARCH (FV split 10→2)
rows, plus three hand-written rows (DIVCO dividend, MULTI bonus+split)."""
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nse_corp_actions import actions_by_symbol, fetch_ex_date, price_factor  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "corp_actions_sample.json"


@pytest.fixture
def sample():
    return json.loads(FIX.read_text(encoding="utf-8"))


class _Boom:
    def get(self, *a, **k):
        raise OSError("network down")


def test_bonus_one_for_one_halves():
    assert price_factor("Bonus 1:1") == pytest.approx(0.5)


def test_bonus_a_for_b():
    assert price_factor("Bonus 1:2") == pytest.approx(2 / 3)


def test_split_ten_to_two():
    assert price_factor(
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    ) == pytest.approx(0.2)


def test_dividend_flags_but_does_not_adjust(sample):
    a = actions_by_symbol(sample)["DIVCO"]
    assert a.factor is None and a.flag


def test_bonus_and_split_compose(sample):
    assert actions_by_symbol(sample)["MULTI"].factor == pytest.approx(2 / 3 * 0.5)


def test_techm_30nov_real_row(sample):
    assert actions_by_symbol(sample)["TECHM"].factor == pytest.approx(0.5)


def test_interarch_30nov_real_row(sample):
    assert actions_by_symbol(sample)["INTERARCH"].factor == pytest.approx(0.2)


def test_fetch_never_raises():
    rows, err = fetch_ex_date(date(2026, 11, 30), session=_Boom())
    assert rows == [] and err

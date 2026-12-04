"""Tests for preopen_reasons — reason tiers for pre-open gaps.

Filings fixture: real normalised rows from nse_filings_feed.fetch(days=4,
today=2026-11-30): KEC and E2E order wins (28-Nov), APLAPOLLO M&A (27-Nov 20:49),
noise rows, and BEML/KELLTONTEC/DEEDEV filed AFTER the 09:08 auction on 30-Nov."""
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preopen import AuctionRow, adjust  # noqa: E402
from nse_corp_actions import CorpAction  # noqa: E402
from preopen_reasons import (ReasonRow, fetch_deals_for, pick_primary, reason_window,  # noqa: E402
                             t0_reasons, t1_reasons, t1b_reasons, t2_reasons)

FIX = Path(__file__).parent / "fixtures" / "filings_window_sample.json"
AUCTION_END = datetime(2026, 11, 30, 9, 8, 16)
WIN = reason_window(date(2026, 11, 30), date(2026, 11, 27), AUCTION_END)


@pytest.fixture
def filings():
    return json.loads(FIX.read_text(encoding="utf-8"))["rows"]


def _adj(sym, gap, prev=100.0, actions=None):
    iep = prev * (1 + gap / 100)
    row = AuctionRow(symbol=sym, series="EQ", prev_close=prev, iep=iep, gap_pct=gap,
                     final_qty=100000, auction_value=iep * 100000, buy_qty=1, sell_qty=1,
                     mcap=None, updated_at=AUCTION_END)
    return adjust([row], actions or {})[0]


def _r(sym, tier, later=False):
    return ReasonRow(sym, tier, None, f"{tier} text", f"{sym}:{tier}", None, "rule:test", "high",
                     later_today=later)


def test_window_spans_weekend():
    s, e = reason_window(date(2026, 11, 30), date(2026, 11, 27), AUCTION_END)
    assert s == datetime(2026, 11, 27, 15, 30) and e == AUCTION_END


def test_filed_order_win_is_t1(filings):
    r = t1_reasons([_adj("KEC", 5.1)], filings, WIN)
    assert len(r) == 1 and r[0].tier == "T1" and r[0].bucket == "ORDER_WIN" and not r[0].later_today
    assert r[0].source_ref == "KEC|28-Nov-2026 07:11:16|Bagging/Receiving of orders/contracts"
    assert r[0].url and r[0].derivation == "rule:nse_filings_feed.material"


def test_filing_after_auction_is_not_a_reason(filings):
    r = t1_reasons([_adj("BEML", 3.0)], filings, WIN)
    assert r and all(x.later_today for x in r)


def test_filing_before_window_start_is_ignored(filings):
    narrow = reason_window(date(2026, 11, 30), date(2026, 11, 29), AUCTION_END)   # starts 29-Nov 15:30
    assert t1_reasons([_adj("KEC", 5.1)], filings, narrow) == []


def test_same_day_refiling_does_not_erase_the_window_reason(filings):
    """Newest-first feed: a later same-category KEC filing must not swallow the in-window one."""
    kec = [f for f in filings if f["symbol"] == "KEC"]
    refile = dict(kec[0], when="30-Nov-2026 11:15:00")
    r = t1_reasons([_adj("KEC", 5.1)], [refile] + kec, WIN)
    assert any(x.tier == "T1" and not x.later_today for x in r)
    assert any(x.later_today for x in r)


def test_noise_filing_gives_no_reason(filings):
    assert t1_reasons([_adj("PCJEWELLER", 3.0)], filings, WIN) == []


def test_t0_text_shows_raw_and_adjusted():
    a = _adj("TECHM", -49.78, prev=1600.0, actions={"TECHM": CorpAction("TECHM", ("Bonus 1:1",), 0.5, True)})
    t = t0_reasons([a])[0]
    assert t.tier == "T0" and t.confidence == "certain"
    assert "raw −49.8%" in t.text and "adjusted +0.4%" in t.text


def test_t0_not_adjusted_wording():
    a = _adj("DIVCO", -3.0, actions={"DIVCO": CorpAction("DIVCO", ("Dividend - Rs 5",), None, True)})
    assert t0_reasons([a])[0].text.endswith("not adjusted")


def test_t1b_one_row_per_deal():
    deals = [{"date": "27-NOV-2026", "symbol": "AGIIL", "client": "CRAFT FUND", "side": "SELL",
              "qty": 1094339, "price": 306.0, "deal_type": "BULK"}]
    r = t1b_reasons([_adj("AGIIL", -3.0)], deals)
    assert len(r) == 1 and r[0].tier == "T1b" and "CRAFT FUND SELL 1,094,339" in r[0].text


def test_fetch_deals_for_normalises_nse_rows():
    payload = {"data": [{"BD_DT_DATE": "27-NOV-2026", "BD_SYMBOL": "AGIIL", "BD_CLIENT_NAME": "CRAFT FUND",
                         "BD_BUY_SELL": "SELL", "BD_QTY_TRD": 1094339, "BD_TP_WATP": 306}]}

    class S:
        def get(self, url, **k):
            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return payload
            return R()
    deals, err = fetch_deals_for(date(2026, 11, 27), session=S())
    assert err is None and deals[0]["symbol"] == "AGIIL" and deals[0]["side"] == "SELL"
    assert {d["deal_type"] for d in deals} == {"BULK", "BLOCK"}


def test_cluster_needs_n_and_share():
    rows = [_adj(f"M{i}", 2.5) for i in range(3)] + [_adj(f"F{i}", 0.1) for i in range(20)]
    sec = {r.row.symbol: "Metals & Mining" for r in rows}
    assert t2_reasons(rows, rows[:1], sec) == []                       # 3/23 < 0.25


def test_cluster_fires_on_sector_wide_move():
    rows = [_adj(f"M{i}", 2.5) for i in range(4)] + [_adj("X", 0.1)]
    sec = {r.row.symbol: "Metals & Mining" for r in rows}
    r = t2_reasons(rows, rows[:1], sec)
    assert len(r) == 1 and r[0].tier == "T2" and "4/5 up" in r[0].text and r[0].bucket == "Metals & Mining"


def test_cluster_is_directional():
    rows = [_adj(f"M{i}", 2.5) for i in range(4)] + [_adj("D", -3.0)]
    sec = {r.row.symbol: "Metals & Mining" for r in rows}
    assert t2_reasons(rows, [rows[-1]], sec) == []                     # 1 down of 5


def test_unmapped_sector_never_clusters():
    rows = [_adj(f"U{i}", 3) for i in range(5)]
    assert t2_reasons(rows, rows[:1], {}) == []


def test_primary_prefers_t1_over_t2_and_none_is_explicit():
    p = pick_primary([_r("A", "T2"), _r("A", "T1")], ["A", "B"])
    prim = {x.symbol: x.tier for x in p if x.is_primary}
    assert prim == {"A": "T1", "B": "NONE"}
    assert [x.text for x in p if x.symbol == "B"] == ["No reason on record"]


def test_t0_alone_is_primary():
    assert [x.tier for x in pick_primary([_r("T", "T0")], ["T"]) if x.is_primary] == ["T0"]


def test_t0_yields_primary_to_a_filing():
    p = pick_primary([_r("T", "T0"), _r("T", "T1")], ["T"])
    assert [x.tier for x in p if x.is_primary] == ["T1"] and len(p) == 2


def test_later_today_never_primary():
    p = pick_primary([_r("L", "T1", later=True)], ["L"])
    assert {x.tier for x in p if x.is_primary} == {"NONE"} and len(p) == 2

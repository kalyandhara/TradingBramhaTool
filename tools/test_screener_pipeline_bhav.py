"""Bhavcopy normalisation: open/high/low ride along with the existing columns."""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screener_pipeline as sp  # noqa: E402


def _udiff_frame():
    # The UDiFF layout NSE has published since 2024 (column names as in the file).
    return pd.DataFrame({
        "TckrSymb": ["KEC", "ZETWERK", "XBE"], "SctySrs": ["EQ", "EQ", "BE"],
        "OpnPric": [900.0, 199.0, 10.0], "HghPric": [950.0, 205.0, 11.0],
        "LwPric": [890.0, 190.0, 9.0], "ClsPric": [940.0, 200.0, 10.5],
        "PrvsClsgPric": [860.0, 187.26, 10.0], "TtlTradgVol": [1000, 2000, 5],
        "TtlTrfVal": [9.4e5, 4.0e5, 50.0], "TradDt": ["2026-11-30"] * 3,
    })


def test_frame_has_ohl_columns():
    out = sp._normalise_bhav(_udiff_frame())
    assert list(out["symbol"]) == ["KEC", "ZETWERK"]                 # EQ only
    row = out.set_index("symbol").loc["KEC"]
    assert (row["open"], row["high"], row["low"], row["close"]) == (900.0, 950.0, 890.0, 940.0)


def test_missing_ohl_columns_are_nan_not_zero():
    f = _udiff_frame().drop(columns=["OpnPric", "HghPric", "LwPric"])
    out = sp._normalise_bhav(f)
    assert out["open"].isna().all() and out["high"].isna().all() and out["low"].isna().all()


def test_existing_columns_unchanged():
    out = sp._normalise_bhav(_udiff_frame())
    assert {"symbol", "turnover", "volume", "close", "prev_close", "trade_date"} <= set(out.columns)
    assert out.set_index("symbol").loc["KEC", "turnover"] == 9.4e5

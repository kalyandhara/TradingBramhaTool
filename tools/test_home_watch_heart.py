"""Hearts on the Home tables: one click adds, never overwrites a watched name."""
import json

import pandas as pd
import pytest

import portfolio_db as db
from desk_pages import home_layout as hl
from desk_pages import pre_open_gaps as pog


class _St:
    def __init__(self):
        self.session_state, self.toasts = {}, []

    def toast(self, m): self.toasts.append(m)


@pytest.fixture
def env(monkeypatch):
    st, added, held = _St(), [], ["OLD"]
    monkeypatch.setattr(hl, "st", st)
    monkeypatch.setattr(db, "get_watchlist", lambda: pd.DataFrame({"symbol": held}))
    monkeypatch.setattr(db, "add_watchlist_symbol", lambda s, n="": added.append((s, n)))
    return st, added


def _take(*reqs):
    hl.st.session_state["k"] = {"watch": [{"symbol": s, "n": n} for s, n in reqs]}
    hl.take_watch_requests("k", {"NEW", "NEW2", "OLD"}, "T")


def test_click_adds_once_with_its_source(env):
    st, added = env
    _take(("NEW", 1))
    _take(("NEW", 1))                     # the value persists across reruns
    assert added == [("NEW", "T")] and len(st.toasts) == 1


def test_quick_second_click_is_not_lost(env):
    _take(("NEW", 1), ("NEW2", 2))
    assert [s for s, _ in env[1]] == ["NEW", "NEW2"]


def test_watched_name_is_not_overwritten(env):
    _take(("OLD", 2))
    assert env[1] == []


def test_unknown_symbol_and_empty_value_ignored(env):
    _take(("EVIL", 3))
    hl.st.session_state["k"] = None
    hl.take_watch_requests("k", {"NEW"}, "T")
    assert env[1] == []


@pytest.mark.parametrize("no_check", [True, False])
def test_every_scan_table_row_gets_a_heart(env, monkeypatch, no_check):
    seen = {}
    monkeypatch.setattr(hl, "_rail_component", lambda: lambda **k: seen.update(k) or None)
    monkeypatch.setattr(hl, "_company_names", lambda: {})
    monkeypatch.setattr(hl.wr, "read_sparks", lambda: {})
    df = pd.DataFrame({"symbol": ["NEW", "OLD"], "close": [1.0, 2.0], "p": [0.1, 0.2]})
    assert hl.scan_table(df, [], key="k", close_col="close", pct_col="p", no_check=no_check) == []
    seen.pop("on_change")
    json.dumps(seen)                      # everything else goes to the browser
    assert seen["watch_btn"] and [r["watched"] for r in seen["rows"]] == [False, True]


def test_gap_heart_states_and_escaping():
    assert "♡" in pog._watch_btn("ABC", False)
    on = pog._watch_btn("ABC", True)
    assert "♥" in on and 'class="wl on"' in on
    assert "<b>" not in pog._watch_btn('"><b>', False)

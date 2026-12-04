#!/usr/bin/env python3
"""Tests for stock_compare page — import + registration only, no Streamlit runtime,
no network."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import desk_pages as dpages

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{(' -- ' + detail) if detail else ''}")
        print(f"  FAIL {name} {detail}")


def _mod():
    import importlib
    return importlib.import_module("desk_pages.stock_compare")


def test_page_registered():
    check("Stock Comparison in PAGES", "Stock Comparison" in dpages.PAGES)
    check("module is stock_compare", dpages.PAGES.get("Stock Comparison") == "stock_compare")


def test_render_callable():
    check("render is callable", callable(_mod().render))


def test_swap_exchanges_symbols():
    state = _mod()._apply_action({"sc_a": "RELIANCE.NS", "sc_b": "TCS.NS"}, "swap")
    check("swap exchanges", state["sc_a"] == "TCS.NS" and state["sc_b"] == "RELIANCE.NS")


def test_swap_preserves_empty():
    state = _mod()._apply_action({"sc_a": "", "sc_b": "TCS.NS"}, "swap")
    check("swap with empty A", state["sc_a"] == "TCS.NS" and state["sc_b"] == "")


def test_pill_sets_both():
    state = _mod()._apply_action({"sc_a": "", "sc_b": ""}, "pill", ("RELIANCE.NS", "TCS.NS"))
    check("pill fills both", state["sc_a"] == "RELIANCE.NS" and state["sc_b"] == "TCS.NS")


def test_pill_overwrites():
    state = _mod()._apply_action({"sc_a": "AAA", "sc_b": "BBB"}, "pill", ("RELIANCE.NS", "TCS.NS"))
    check("pill overwrites", state["sc_a"] == "RELIANCE.NS" and state["sc_b"] == "TCS.NS")


if __name__ == "__main__":
    test_page_registered()
    test_render_callable()
    test_swap_exchanges_symbols()
    test_swap_preserves_empty()
    test_pill_sets_both()
    test_pill_overwrites()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES:")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("\nAll 6 checks passed.")

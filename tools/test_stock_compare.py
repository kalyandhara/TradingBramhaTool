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


def test_page_registered():
    check("Stock Comparison in PAGES", "Stock Comparison" in dpages.PAGES)
    check("module is stock_compare", dpages.PAGES.get("Stock Comparison") == "stock_compare")


def test_render_callable():
    import importlib
    mod = importlib.import_module("desk_pages.stock_compare")
    check("render is callable", callable(mod.render))


if __name__ == "__main__":
    test_page_registered()
    test_render_callable()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURES:")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("\nAll 3 checks passed.")

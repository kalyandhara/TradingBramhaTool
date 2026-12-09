#!/usr/bin/env python3
"""scan_result.py — the one hit shape every scanner path emits (yt8).

── Why a schema module at all ────────────────────────────────────────────────
Five execution paths used to produce five subtly different hit dicts, and every
downstream consumer (Hub cards, digest, backtest harness, confluence reports)
had to guess which keys were present. `scanner_daily_runner.scan_one` is now
the single executor, so annotating HERE means nightly batch, batch-runner,
Hub single-scan, Hub pipeline and the SwingEdge desk all emit the same shape
without any caller having to remember to.

── What gets stamped ─────────────────────────────────────────────────────────
    scanner         — which scanner produced the hit (setdefault: a scanner
                      that already names itself is not overwritten)
    has_plan        — live truth: does THIS hit carry entry+stop+target with
                      usable values (scanner_plans.has_plan). Per-hit, not
                      per-scanner — the census says what a scanner CAN emit,
                      this says what THIS row actually carries.
    plan_coverage   — the scanner's census state (FULL / PARTIAL / NONE /
                      BILATERAL / UNSEEN), or None when no census is cached.
                      UNSEEN is not a verdict; None means NOT MEASURED.

Consumers that score realised R (`backtest._simulate_plan`) should gate on
`has_plan`, not on `plan_coverage` — the census is a capability record that
ages, the flag is measured on the row in front of you.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent

#: Keys every consumer may rely on. `symbol` is the only hard requirement —
#: a hit without one cannot be rendered, saved or scored. Everything else is
#: additive: scanners keep emitting their own extras.
REQUIRED_FIELDS = ("symbol",)

#: Census state per scanner name, built lazily once per process. The census
#: file is committed and changes only when someone re-probes, so one read is
#: enough — but a missing/corrupt file must read as NOT MEASURED (None), never
#: as "no plans" (the scanner_plans UNSEEN lesson applies to the file too).
_state_cache: Optional[dict[str, str]] = None
_state_loaded = False


def _census_states() -> dict[str, str]:
    """scanner name -> census state, or {} when unmeasured."""
    global _state_cache, _state_loaded
    if not _state_loaded:
        _state_loaded = True
        _state_cache = {}
        try:
            import scanner_plans as sp
            res = sp.load()
            if res:
                for name, entry in res.get("scanners", {}).items():
                    _state_cache[name] = sp.classify(entry, name)
        except Exception:
            _state_cache = {}
    return _state_cache or {}


def census_state(scanner_name: str) -> Optional[str]:
    """The scanner's census state, or None when no census is cached."""
    return _census_states().get(scanner_name)


def annotate(scanner_name: str, hits: list[dict]) -> list[dict]:
    """Stamp `scanner` / `has_plan` / `plan_coverage` onto each hit, in place.

    Returns the same list for call-site convenience. Non-dict entries are
    passed through untouched — a scanner returning garbage should fail loudly
    downstream, not be silently rewritten here.
    """
    try:
        import scanner_plans as sp
        has_plan = sp.has_plan
    except Exception:
        def has_plan(hit):  # pragma: no cover - scanner_plans is checked in
            return all(isinstance(hit, dict) and hit.get(f) is not None
                       for f in ("entry", "stop", "target"))
    state = census_state(scanner_name)
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        hit.setdefault("scanner", scanner_name)
        hit["has_plan"] = bool(has_plan(hit))
        hit["plan_coverage"] = state
    return hits


def missing_required(hit: dict) -> list[str]:
    """Required fields absent or unusable on a hit — for tests/lints, not hot paths."""
    if not isinstance(hit, dict):
        return list(REQUIRED_FIELDS)
    out = []
    for f in REQUIRED_FIELDS:
        v = hit.get(f)
        if v is None or (isinstance(v, float) and v != v):
            out.append(f)
    return out

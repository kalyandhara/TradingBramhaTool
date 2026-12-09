"""Tests for scan_result annotation (yt8) — the shape every scan path emits."""
import scan_result as sr


def test_annotate_stamps_scanner_plan_and_coverage(monkeypatch):
    monkeypatch.setattr(sr, "_census_states", lambda: {"S1": "FULL"})
    hits = [{"symbol": "A", "entry": 1, "stop": 0.9, "target": 1.2},
            {"symbol": "B"}]
    out = sr.annotate("S1", hits)
    assert out[0]["scanner"] == "S1"
    assert out[0]["has_plan"] is True
    assert out[0]["plan_coverage"] == "FULL"
    assert out[1]["has_plan"] is False
    assert out[1]["plan_coverage"] == "FULL"


def test_annotate_does_not_overwrite_existing_scanner(monkeypatch):
    monkeypatch.setattr(sr, "_census_states", lambda: {})
    hits = [{"symbol": "A", "scanner": "Original"}]
    sr.annotate("Other", hits)
    assert hits[0]["scanner"] == "Original"
    assert hits[0]["plan_coverage"] is None  # no census -> NOT MEASURED


def test_has_plan_semantics_via_sp():
    import scanner_plans as sp
    assert sp.has_plan({"entry": 1, "stop": 0.9, "target": 1.2})
    assert not sp.has_plan({"entry": 1, "stop": None, "target": 1.2})
    assert not sp.has_plan({"entry": 1, "stop": float("nan"), "target": 1.2})
    assert not sp.has_plan({"entry": 1, "stop": 0.9})


def test_missing_required():
    assert sr.missing_required({"symbol": "A"}) == []
    assert sr.missing_required({"symbol": None}) == ["symbol"]
    assert sr.missing_required({}) == ["symbol"]
    assert sr.missing_required("junk") == ["symbol"]


def test_scan_one_annotates_hits(monkeypatch):
    """The executor stamps every path's hits — nightly, batch, Hub, SwingEdge."""
    import scanner_daily_runner as r
    class _Router:
        def __call__(self, name): return None
    monkeypatch.setitem(r.sc.SCANNERS, "__ok", object())
    monkeypatch.setattr(r.sc, "run_scanner",
                        lambda *a, **k: [{"symbol": "A", "entry": 1,
                                          "stop": 0.9, "target": 1.1}])
    hits = r.scan_one("__ok", ["A"], _Router(), None)
    assert hits[0]["scanner"] == "__ok"
    assert hits[0]["has_plan"] is True
    assert "plan_coverage" in hits[0]

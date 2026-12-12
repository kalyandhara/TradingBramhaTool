"""stage_analysis.js (bead 90g) — weekly Weinstein stages, run through node like test_fvg_inversion.py."""
from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
from pathlib import Path

import pytest

MOD = str(Path(__file__).resolve().parent / "stage_analysis.js").replace("\\", "/")
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

T0 = 1700438400          # 2023-11-20, a Monday, 00:00 UTC
WEEK = 604800
FAST = {"maLen": 5, "slopeLen": 1, "flatPct": 0.5, "confirm": 2, "volLen": 10, "rsLen": 10}


def run(bars, bench=None, opts=None, raw_opts: str | None = None):
    o = raw_opts if raw_opts is not None else json.dumps(opts or {})
    js = (f"require({MOD!r}); process.stdout.write(JSON.stringify("
          f"StageAnalysis.compute({json.dumps(bars)}, {json.dumps(bench)}, {o})));")
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def mk(closes, vols=None, spread=0.01):
    vols = vols or [1.0] * len(closes)
    return [{"time": T0 + i * WEEK, "open": c, "high": c * (1 + spread), "low": c * (1 - spread),
             "close": c, "volume": v} for i, (c, v) in enumerate(zip(closes, vols))]


def rising(n, start=100.0, g=1.03):
    return [start * g ** i for i in range(n)]


def test_rising_series_is_stage_2_from_first_staged_bar():
    r = run(mk(rising(30)), opts=FAST)
    first = 6                                    # maLen + slopeLen
    assert all(s is None for s in r["stage"][:first])
    assert r["stage"][first] == 2 and r["undetermined"][first] is False
    assert r["changes"] == []                    # the first stage never gets a marker


def test_flat_after_2_is_3_and_flat_after_4_is_1():
    up = run(mk(rising(15) + [rising(15)[-1]] * 15), opts=FAST)
    assert any(c["from"] == 2 and c["to"] == 3 for c in up["changes"])
    down = run(mk(rising(15, g=0.97) + [rising(15, g=0.97)[-1]] * 15), opts=FAST)
    assert down["stage"][6] == 4
    assert any(c["from"] == 4 and c["to"] == 1 for c in down["changes"])


def test_one_week_flicker_needs_confirmation():
    closes = rising(30)
    closes[20] = closes[19] * 0.9               # one bad week inside an uptrend
    assert run(mk(closes), opts=FAST)["changes"] == []
    assert run(mk(closes), opts={**FAST, "confirm": 1})["changes"] != []   # proves the test bites


BASE = rising(15, start=150, g=0.97) + [100, 102, 98, 101, 99, 103, 100, 97, 101, 100, 102, 99, 100, 101, 100]
BREAK = [106 * 1.06 ** i for i in range(10)]


def test_box_is_run_high_and_low():
    bars = mk(BASE + BREAK)
    r = run(bars, opts=FAST)
    for b in r["boxes"]:
        idx = range(b["startIdx"], b["endIdx"] + 1)
        assert all(r["stage"][i] == b["stage"] for i in idx)
        assert b["high"] == max(bars[i]["high"] for i in idx)
        assert b["low"] == min(bars[i]["low"] for i in idx)
    assert any(b["stage"] == 1 for b in r["boxes"])


def test_volume_breakout_label_needs_volume_and_box_break():
    closes = BASE + BREAK
    loud = [1.0] * len(BASE) + [10.0] * len(BREAK)
    r = run(mk(closes, loud), opts=FAST)
    c12 = [c for c in r["changes"] if c["from"] == 1 and c["to"] == 2]
    assert c12 and c12[0]["label"] == "Stage 2 · volume breakout"
    quiet = run(mk(closes), opts=FAST)
    q12 = [c for c in quiet["changes"] if c["from"] == 1 and c["to"] == 2]
    assert q12 and q12[0]["label"] == "Stage 2"


def test_loud_volume_but_close_inside_box_is_plain_stage_2():
    brk = [101, 103, 104, 105, 106, 107, 108, 109, 110, 111]   # confirming close 104 <= box high 104.03
    closes = BASE + brk
    loud = [1.0] * len(BASE) + [10.0] * len(brk)
    r = run(mk(closes, loud), opts=FAST)
    c12 = [c for c in r["changes"] if c["from"] == 1 and c["to"] == 2]
    assert c12, r["changes"]
    box = [b for b in r["boxes"] if b["stage"] == 1][0]
    assert closes[c12[0]["idx"]] <= box["high"]
    assert r["volRatio"][c12[0]["idx"]] >= 1.5
    assert c12[0]["label"] == "Stage 2"


def test_box_from_guessed_first_stage_is_not_a_real_base():
    closes = [100.0] * 20 + [106 * 1.06 ** i for i in range(10)]   # flat start: guessed stage, then loud break
    loud = [1.0] * 20 + [10.0] * 10
    r = run(mk(closes, loud), opts=FAST)
    c12 = [c for c in r["changes"] if c["from"] in (1, 3) and c["to"] == 2]
    assert r["undetermined"][6] is True
    assert c12, r["changes"]
    assert c12[0]["label"] == "Stage 2"


def test_direct_4_to_2_is_no_base_and_never_a_breakout():
    closes = rising(15, start=150, g=0.95) + rising(8, start=120, g=1.2)
    loud = [1.0] * 15 + [10.0] * 8
    r = run(mk(closes, loud), opts=FAST)
    c42 = [c for c in r["changes"] if c["from"] == 4 and c["to"] == 2]
    assert c42, r["changes"]                     # if the series does not jump, change the numbers, not this
    assert c42[0]["label"] == "Stage 2 (no base)"
    assert all("volume" not in c["label"] for c in r["changes"] if c["from"] != 1)


def test_first_stage_guess_is_undetermined_and_unmarked():
    flat = [100.0] * 30                          # flat SMA, no prior stage -> guessed 1 or 3
    r = run(mk(flat), opts=FAST)
    assert r["stage"][6] in (1, 3) and r["undetermined"][6] is True
    assert r["summary"]["undetermined"] is True and r["changes"] == []
    assert run(mk(rising(30)), opts=FAST)["undetermined"][6] is False


def test_partial_last_week_never_confirms():
    closes = rising(20) + [rising(20)[-1] * 0.5]     # last week crashes
    bars = mk(closes)
    last_week = "2024-04-08"                         # utc date of bar 20 (T0 + 20 weeks)
    done = run(bars, opts={**FAST, "confirm": 1, "todayIST": "2030-01-01"})
    assert any(c["idx"] == 20 for c in done["changes"])
    live = run(bars, opts={**FAST, "confirm": 1, "todayIST": last_week})
    assert all(c["idx"] < 20 for c in live["changes"])
    assert live["stage"][20] is None
    assert live["summary"]["inProgress"] is True and live["summary"]["provisionalStage"] in (1, 2, 3, 4)


def test_bad_options_are_clamped_and_never_nan():
    raw = "{maLen: 0, slopeLen: -3, flatPct: 1e9, confirm: NaN, volLen: Infinity, volMult: 'x', rsLen: 9999}"
    r = run(mk(rising(150)), raw_opts=raw)
    assert r["opts"] == {"maLen": 5, "slopeLen": 1, "flatPct": 10, "confirm": 2, "volLen": 10,
                         "volMult": 1.5, "rsLen": 104, "todayIST": None}
    assert all(s is None or s in (1, 2, 3, 4) for s in r["stage"])


def test_mansfield_rs_matches_hand_value_and_nulls():
    closes = rising(40)
    bench = [{"time": T0 + i * WEEK, "close": 100.0} for i in range(40)]
    r = run(mk(closes), bench, FAST)
    ratio = [c / 100.0 for c in closes]
    want = (ratio[-1] / (sum(ratio[-10:]) / 10) - 1) * 100
    assert math.isclose(r["rs"][-1], want, rel_tol=1e-9)
    assert all(v is None for v in run(mk(closes), None, FAST)["rs"])
    lead = [{"time": b["time"], "close": None if i < 12 else 100.0} for i, b in enumerate(bench)]
    rl = run(mk(closes), lead, FAST)["rs"]
    assert all(v is None for v in rl[:21]) and rl[21] is not None


def test_warm_up_with_defaults():
    r = run(mk(rising(60)))
    assert all(s is None for s in r["stage"][:34]) and r["stage"][34] == 2
    assert r["summary"]["name"] == "Advancing" and r["summary"]["weeksInStage"] == 60 - 34


def test_no_look_ahead_on_prefixes():
    rnd = random.Random(7)
    closes, p = [], 100.0
    for _ in range(90):
        p *= 1 + rnd.gauss(0, 0.04)
        closes.append(p)
    bars = mk(closes, [rnd.uniform(1, 3) for _ in closes])
    bench = [{"time": b["time"], "close": 100 + i * 0.3} for i, b in enumerate(bars)]
    opts = {"maLen": 10, "slopeLen": 2, "confirm": 2, "rsLen": 20}
    full = run(bars, bench, opts)
    for k in (40, 55, 70, 85):
        part = run(bars[:k], bench[:k], opts)
        assert part["stage"] == full["stage"][:k]
        assert part["rs"] == full["rs"][:k]
        assert part["changes"] == [c for c in full["changes"] if c["idx"] < k]

import numpy as np
import pandas as pd
import pytest

import adx_di_ema50_study as st


def _frames(n_sym=40, n=900, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    out = {}
    for k in range(n_sym):
        c = 100 * np.exp(np.cumsum(rng.normal(0, .018, n)))
        o = np.r_[100, c[:-1]] * np.exp(rng.normal(0, .004, n))
        hi = np.maximum(o, c) * (1 + rng.uniform(0, .01, n))
        lo = np.minimum(o, c) * (1 - rng.uniform(0, .01, n))
        out[f"S{k}"] = pd.DataFrame(dict(open=o, high=hi, low=lo, close=c, volume=1e7), index=idx)
    return out


@pytest.mark.parametrize("side", ["bull", "bear"])
def test_event_rules_and_no_look_ahead(side):
    f = _frames(1)["S0"]
    ev = st.events(f, side)
    assert ev.sum() > 3
    p, m, a = (x.to_numpy() for x in st.sc._adx_di_series(f))
    e = f.close.ewm(span=50, adjust=False).mean().to_numpy()
    s = 1 if side == "bull" else -1
    for i in np.flatnonzero(ev):
        assert s * (p[i] - m[i]) > 0 and a[i] > 20 and a[i] > a[i - 1]
        assert s * (f.close.iloc[i] - e[i]) > 0
        assert any(s * (p[j - 1] - m[j - 1]) <= 0 < s * (p[j] - m[j]) for j in range(i - 10, i + 1))
        assert st.events(f.iloc[:i + 1], side)[i]
    for cut in (300, 555, 801):
        assert (st.events(f.iloc[:cut], side) == ev[:cut]).all()


def test_excess_is_next_open_to_open_minus_universe():
    fr = _frames(25)
    pan = st.Panel(fr)
    t = 400
    raw = np.array([f.open.iloc[t + 21] / f.open.iloc[t + 1] - 1 for f in fr.values()])
    np.testing.assert_allclose(pan.excess[20][t], raw - raw.mean(), atol=1e-12)


def test_no_effect_panel_is_not_significant():
    ps = [st.measure(st.Panel(_frames(seed=s)), "bull")["p_rot"] for s in range(2, 8)]
    assert sum(p < .05 for p in ps) <= 1


def test_planted_effect_is_found():
    pan = st.Panel(_frames(seed=9))
    pan.excess[20] = pan.excess[20] + 0.02 * pan.mask("bull")
    r = st.measure(pan, "bull")
    assert r["p_rot"] < .05 and r["h20"]["excess_pct"] > 1


def test_verdicts():
    def d(x, n=999, k=500): return {"h20": {"excess_pct": x, "events": n, "dates": k}}
    v = st.verdict
    assert v("bull", d(1), d(1), .01, .3) == "WORKS"
    assert v("bull", d(1), d(.1), .01, .3) == "NO EDGE"
    assert v("bull", d(-1), d(1), .01, .3) == "BACKFIRES"
    assert v("bear", d(-1), d(-.1), .01, .3) == "WORKS"
    assert v("bear", d(1), d(1), .01, .3) == "BACKFIRES"
    assert v("bull", d(1), d(1), .2, .3) == "NO EDGE"
    assert v("bull", d(1, 10), d(1), .01, .3) == "TOO FEW"
    assert st.holm([.01, .04]) == [.02, .04]

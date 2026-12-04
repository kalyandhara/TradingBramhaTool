# Business Direction Panel — Training & Handover Manual

**Feature:** Four-axis business-direction assessment (trajectory, valuation vs own history, earnings quality, capital allocation) with a combined direction word, coverage reporting, CLI, and Streamlit desk render.

**PR:** #40 — https://github.com/kalyandhara/TradingBramhaTool/pull/40  
**Branch:** `feat/pa-pdf-and-yf-breakouts` → `master`  
**Audience:** GitHub contributors and reviewers  
**Medium:** Markdown documentation  

---

## 1. What this feature does

Static ratios (P/E, ROE, dividend yield, FCF, debt-free) are descriptors, not buy signals. What matters is **where the business is heading**, what you paid relative to that business's own history, whether the profit is real, and where capital is deployed.

The business-direction panel answers those questions as a first-class desk panel:

| Axis | Question | What high / low means |
|------|----------|----------------------|
| `trajectory` | Is the business accelerating or decelerating? | Revenue/profit YoY vs 3Y CAGR gap, margin stability |
| `valuation_vs_history` | Is price cheap vs this business's own history? | Current P/E/PB vs own 3Y median year-end band |
| `earnings_quality` | Is the profit real? | FCF vs net profit gap, FCF negative streak, debtor days trend, dividend coverage |
| `capital_allocation` | Where is money deployed? | Reinvestment rate (capex/depreciation), ROCE trend |

Each axis returns **score / verdict / missing** (three-state). A combined `direction_word` (IMPROVING / STABLE / DETERIORATING) and `direction_score` roll up across axes that scored.

**Context, not a signal.** There is no BUY/SELL, no master /100. Missing input → `score=None`, never a neutral 50. Coverage is reported honestly as `{have, total, missing}`.

---

## 2. Files

| File | Purpose |
|------|---------|
| `tools/business_direction.py` | Pure computation module: `assess()`, four axis scorers, `_curve`/`_axis` primitives, CLI `main()` |
| `tools/test_business_direction.py` | 43 synthetic-payload tests, no network, runnable with `py -3` |
| `tools/desk_pages/stock_panels.py` | Streamlit render: `render_business_direction_panel(symbol, assessment)` (added in PR #40) |
| `.internal/specs/2026-11-29-business-direction-panel-design.md` | Approved design spec |
| `docs/superpowers/plans/2026-11-29-business-direction-panel.md` | 10-task implementation plan |

No new network calls inside `business_direction.py` — it receives already-fetched payloads (`fundamentals` = yfinance `.info`, `deep` = `derive_fundamentals()` output, `closes` = optional price series).

---

## 3. Installation steps

The project runs on Python 3 with no external dependencies for the computation module itself.

### 3.1 Prerequisites

- Python 3.9+ (the repo uses `py -3` on Windows)
- Existing project dependencies already installed (`fundamentals_deep`, `council`, `fundamental_panel`, `report_style`, `streamlit`, `pandas` for the desk render)

The module imports cleanly with stdlib only:

```bash
py -3 -c "import sys; sys.path.insert(0, 'tools'); import business_direction; print('OK')"
```

### 3.2 Run the test suite (recommended first step)

All 43 checks use synthetic payloads — no network, no API keys:

```bash
py -3 tools/test_business_direction.py
```

Expected output ends with `All placeholder tests passed.` with no `FAIL` lines.

### 3.3 Run the CLI (touches network — fetches live statements)

```bash
py -3 tools/business_direction.py TITAN.NS
py -3 tools/business_direction.py TITAN.NS RELIANCE.NS --json assessment.json
```

Output per symbol:

```
TITAN.NS: IMPROVING (score 78)  coverage 8/8
  Trajectory                72    STRONG      Rev YoY 25.0% vs 3Y CAGR 10.0% (+15.0pp)
  Valuation vs History      68    MODERATE    P/E 18.5x vs own 3Y median 22.0x (-15.9%)
  Earnings Quality          85    STRONG      FCF 120 vs net profit 100 (+20.0%)
  Capital Allocation        89    STRONG      ROCE +4.00pp YoY
```

`--json PATH` writes the full assessment dict to a file.

### 3.4 Use the Streamlit render (desk panel)

The render lives in `tools/desk_pages/stock_panels.py` alongside the existing desk panels:

```python
from business_direction import assess
from desk_pages.stock_panels import render_business_direction_panel

assessment = assess("TITAN.NS", fundamentals=info, deep=deep, closes=closes)
render_business_direction_panel("TITAN.NS", assessment)
```

It reuses the existing `rs` primitives (`rs.section`, `rs.chip`, `rs.donut`, `rs.card`, `rs.TOKENS`) — same visual language as `render_fundamental_signals`. No new imports required in `stock_panels.py`.

---

## 4. Pipeline architecture

```
caller (dashboard / CLI / test)
  ├── fundamentals = yfinance .info (cached elsewhere)
  ├── deep = derive_fundamentals(symbol)  (statements + quarters)
  └── closes = price DataFrame (optional, for year-end PE band)
        ↓
business_direction.assess(symbol, fundamentals, deep, closes=None)
  ├── trajectory: deep.annual YoY gaps, deep.margin_cv
  ├── valuation_vs_history: fundamental_panel.pe_at_year_ends(deep.annual, closes), .info pe/pb
  ├── earnings_quality: deep.fcf, deep.fcf_negative_streak, deep.debtor_days, .info dividend yield + eps
  └── capital_allocation: deep capex/depreciation proxy, roce_trend (from deep)
        ↓
returns {axes, direction_word, direction_score, coverage, symbol}
        ↓
render_business_direction_panel()  (Streamlit)  OR  CLI text / --json JSON
```

### Axis result shape (matches `fundamental_score._axis`)

```python
{
    "axis": str,
    "label": str,
    "score": int | None,      # 0-100, None if missing
    "verdict": str | None,    # STRONG / MODERATE / WEAK / POOR / None
    "drivers": str,           # human-readable text per resolved input
    "missing": list[str],     # input keys that did not resolve
    "n_used": int,            # sub-scores that resolved
    "n_possible": int,        # total sub-scores attempted
}
```

### Combined output shape

```python
{
    "symbol": str,
    "axes": {name: axis_result},       # trajectory, valuation_vs_history, earnings_quality, capital_allocation
    "direction_word": str | None,      # IMPROVING / STABLE / DETERIORATING / None
    "direction_score": int | None,     # mean of axes that scored
    "coverage": {"have": int, "total": int, "missing": list[str]},
}
```

### Direction-word cut points

| Score | Word |
|-------|------|
| >= 70 | IMPROVING |
| 50–69 | STABLE |
| < 50 | DETERIORATING |
| None | None (no axis scored) |

---

## 5. Key conventions (enforced across the feature)

- **No overall /100 master score** — `direction_score` is a mean of axes that scored, framed as a directional read, not a quality verdict.
- **Context, not a signal** — no BUY/SELL anywhere; captions state "descriptive only."
- **Three-state scoring** — score / verdict / missing, matching `value_screen` and `fundamental_score`.
- **Missing → None, never 50** — an axis with only missing inputs scores `score=None`, `verdict=None`.
- **Coverage-honest** — `have / total` metric inputs reported; gaps are never pretended as measured.
- **Stdlib only** in `business_direction.py` — `argparse`, `json`, `math`, `statistics`, `sys`, `typing`.
- **Graceful degradation** — each axis degrades to `score=None` when its inputs are missing; one bad field never kills a run.

---

## 6. CLI reference

```
py -3 tools/business_direction.py <symbol> [symbols...] [--json PATH]
```

| Argument | Meaning |
|----------|---------|
| `symbols` | One or more ticker symbols (positional, `nargs="*"`) |
| `--json PATH` | Write full assessment JSON to `PATH` |

Exit codes:
- `0` — success (symbols processed, even if some failed individually)
- `1` — no symbols provided (prints usage)

The CLI imports `fundamentals_deep` and `council` lazily inside `main()`, so the module imports cleanly without network dependencies.

---

## 7. Test suite

`tools/test_business_direction.py` — 43 checks, check-based runner (no pytest dependency):

- `_curve`: missing → None, NaN → None, clamping, interpolation, descending anchors
- `_axis`: all missing, mean agg, min_drag
- Trajectory: improving, deteriorating, partial missing, all missing
- Valuation: discount vs history, premium vs history, no closes, fewer than 2 year-ends, no PE
- Earnings quality: high, low, min_drag not compensable, partial missing, all missing, divide-by-zero guard
- Capital allocation: high, low, depreciation=0 guard, all missing
- `assess()`: improving, deteriorating, mixed→STABLE, deep=None, cut points (70/50/49)
- CLI: `--help` exits 0, no symbols returns 1

Run: `py -3 tools/test_business_direction.py`

---

## 8. Review focus for reviewers

These are the input classes most likely to bite a consumer of this software, each pinned to a test:

1. **Missing `closes`** — valuation_vs_history reports missing inputs, score=None; combined direction_word still computed from remaining axes.
2. **Deep payload with no `annual` / `quarters`** — all axes degrade to missing, `direction_word=None`, no crash.
3. **Divide-by-zero guards** — depreciation=0 for reinvestment rate skips that sub-score; net_profit=0 skips FCF gap.
4. **NaN / non-numeric values in numeric fields** — treated as missing via `_f()`, never crash.
5. **`direction_word` exact cut points** — 70 → IMPROVING, 50 → STABLE, 49 → DETERIORATING.

---

## 9. Handover checklist

- [ ] `py -3 tools/test_business_direction.py` — all 43 checks pass
- [ ] `py -3 tools/business_direction.py <symbol>` — CLI runs end-to-end on a real symbol
- [ ] `import desk_pages.stock_panels` — Streamlit render imports without syntax/import errors
- [ ] `assess()` returns shaped dict `{symbol, axes, direction_word, direction_score, coverage}`
- [ ] Missing input → `score=None` (never 50) verified across all four axes
- [ ] Coverage `{have, total, missing}` populated correctly
- [ ] PR #40 merged to `master` (pending reviewer action)

---

## 10. Where to go from here

Known follow-ups flagged in the design spec (not in scope for PR #40):

- **Anchor calibration** — percentile bands are fixed starting points; tune via `calibrate_bands.py` against measured NSE distribution.
- **P/B sub-score** — year-end book values aren't in `deep.annual`; P/B is skipped unless resolvable from the band.
- **Buyback/dividend trend** — capital allocation buyback/div trend noted as YAGNI; can be added if resolvable from existing payloads.
- **Desk wiring** — `render_business_direction_panel` is written but not yet called from a dashboard page; wire it into the stock analyzer flow when the product team is ready.

---

*End of manual. Questions about this feature? Refer to the design spec at `.internal/specs/2026-11-29-business-direction-panel-design.md` or the implementation plan at `docs/superpowers/plans/2026-11-29-business-direction-panel.md`.*
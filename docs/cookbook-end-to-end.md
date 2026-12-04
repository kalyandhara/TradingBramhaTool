# TradingBramha Tool — End-to-End Cookbook

**Audience:** GitHub contributors, reviewers, and operators of the TradingBramha investment-desk toolbox.  
**Medium:** Markdown (repo doc + publishable Artifact).  
**Status:** Reflects the code as it exists on `master` after PR #40 (business direction panel merged).

---

## 0. What this toolbox is

TradingBramha is a **personal research desk**, not a trading system. It is a collection of Python/Streamlit/Node scripts that:

- Scan the NSE universe (bhavcopy + Chartink screeners)
- Score stocks against Minervini, TechnoFunda, and custom quant rules
- Pull fundamental statements (yfinance) and derive history-dependent figures (CAGR, ROCE, FCF, debtor days)
- Read business direction (trajectory, valuation vs own history, earnings quality, capital allocation)
- Track SVP (session volume profile), smart-money confluence, red flags, pre-open gaps, and more
- Persist daily scan output to the Opportunity Hub; run scheduled jobs via a Python registry

**Core philosophy (from project memory):** nulls are calibration, not failure. Missing input → `None`, never a neutral 50. Context, not a signal — no BUY/SELL, no master /100.

---

## 1. Installation & setup

### 1.1 Prerequisites

| Tool | Role |
| --- | --- |
| Python 3.9+ (invoked as `py -3` on Windows) | Core runtime |
| Streamlit | Dashboard (`dashboard_app.py`) |
| yfinance | NSE OHLCV + `.info` fundamentals |
| `ta` | Technical indicators (RSI, ADX, EMA, SMA, ATR) |
| openpyxl | Colour-coded Excel export from the screener pipeline |
| pandas, numpy, requests | Data handling + NSE bhavcopy fetch |
| Node.js | `alert_watcher.js` (SVP alert bot in Node) |

Install the Python stack once:

```bash
py -3 -m pip install streamlit yfinance ta pandas numpy openpyxl plotly
```

### 1.2 Clone & verify

```bash
git clone https://github.com/kalyandhara/TradingBramhaTool.git
cd TradingBramhaTool
git checkout master
```

Sanity check that the modules import with no side effects:

```bash
py -3 -c "import sys; sys.path.insert(0,'tools'); import screener_pipeline, fundamentals_deep, fundamental_score, business_direction, stock_panels; print('imports OK')"
```

Run the business-direction test suite (43 checks, synthetic payloads, no network):

```bash
py -3 tools/test_business_direction.py
# Expect: "All placeholder tests passed." with no FAIL lines
```

### 1.3 Timezone note (read before running anything daily)

The machine runs **US Eastern**; NSE runs **IST** (9.5 hours ahead). Local market-hours windows and local-date joins are off by 9.5h. Anchor to IST or use rolling windows — do not trust local-date filters for NSE data.

---

## 2. Pipeline architecture (end to end)

```text
┌─────────────────────────────────────────────────────────────┐
│  DAILY RUN — screener_pipeline.py (manual or scheduled)     │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  Step 1 — Universe build                                    │
│  ├─ NSE Bhavcopy (top ~5000 by traded value, free, login-free)│
│  ├─ Chartink screeners: Darvas volume-shockers, Nimblr     │
│  └─ Deduplicate → candidate list                            │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  Step 2 — Price data                                        │
│  ├─ Download 300d OHLCV from yfinance (.NS)                │
│  ├─ Nifty 50 reference                                      │
│  └─ Stale-quote guard: yfinance bar accepted only if newer  │
│     than bhavcopy trade date (else fall back to bhavcopy)   │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  Step 3 — Strategy scoring (per stock)                      │
│  ├─ Minervini Trend Template (8 conditions)                │
│  ├─ TechnoFunda-Swing (6 quantifiable conditions)          │
│  ├─ Elliott Wave (wave position, W3/W5 probabilistic targets)│
│  └─ fundamental_score six-axis (FR-2): business vs entry    │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  Step 4 — Export                                            │
│  └─ Colour-coded Excel: "Shortlist" + "EW Detail" sheets    │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│  DESK CONSUMPTION                                           │
│  ├─ Streamlit: py -3 -m streamlit run tools/dashboard_app.py│
│  ├─ Stock Analyzer (3-POV Council: M1 technical, council   │
│  │  verdict, fundamental split)                              │
│  ├─ Business Direction panel (PR #40): four axes + direction│
│  │  word + coverage                                          │
│  └─ Opportunity Hub: daily scan auto-saved (summary + cards)│
└─────────────────────────────────────────────────────────────┘
```

### Key modules (what each owns)

| Module | Owns |
| --- | --- |
| `screener_pipeline.py` | Daily NSE bhavcopy + Chartink → scoring → Excel shortlist |
| `dashboard_app.py` | Manual-trigger Streamlit desk (tabs call existing CLI tools) |
| `desk_pages/stock_panels.py` | Per-stock panels: fundamentals header/history, red flags, ownership, momentum, horizon geometry, business direction |
| `fundamentals_deep.py` | Annual/quarterly statements → CAGR, ROCE, debtor days, FCF, coverage |
| `stock_council.py` | `fetch_fundamentals` (yfinance `.info` snapshot) |
| `fundamental_score.py` | Six-axis scorer (business quality vs entry price split) |
| `business_direction.py` | Four direction axes + direction word + coverage + CLI |
| `smart_money.py` | Smart-money confluence (Layer 4 of institutional stack) |
| `red_flags.py` | Red-flag three-state checklist (FR-4) |
| `opportunity_daily.py` / `opportunity_report.py` | Opportunity Hub persistence (daily summary + frozen card snapshots) |
| `scheduler_core.py` | Job registry for scheduled runs |
| `alert_watcher.js` | Node SVP alert bot (email delivery, blind-pass alarm) |
| `session_volume_profile.js` | SVP 7-factor BUY/SELL/trap-reversal engine (Node) |

---

## 3. Daily runbook (the core loop)

### Morning (IST-aware)

```bash
# 1. Refresh the universe + score + export
py -3 tools/screener_pipeline.py
# → writes colour-coded Excel shortlist + pipeline.log

# 2. Open the desk
py -3 -m streamlit run tools/dashboard_app.py
# → http://localhost:8501 (default). Verify on a fresh :8502 process after edits
#   (stale-module trap: :8501 keeps old helper modules in memory)
```

### Per-stock deep dive (Stock Analyzer)

From the dashboard, open a symbol → **Analyze** deep-link → Stock Analyzer with the 3-POV Council:

1. **M1 technical Overall Rating** (technical lens)
2. **Council verdict** (smart-money + confluence)
3. **Fundamental signals** — business vs entry split (FR-2), never merged into one number

Then the **Business Direction panel** (rendered in `stock_panels.py`):

```text
trajectory        72  STRONG   Rev YoY 25% vs 3Y CAGR 10% (+15pp)
valuation vs hist 68  MODERATE P/E 18.5x vs own 3Y median 22x (-16%)
earnings quality  85  STRONG   FCF 120 vs net profit 100 (+20%)
capital alloc     89  STRONG   ROCE +4.00pp YoY
Direction: IMPROVING (score 78)   coverage 8/8
```

**Read it as context, not a signal.** No BUY/SELL.

### Evening / nightly

- `opportunity_daily` job auto-saves the day's scan to `daily_opportunities` (summary) + `daily_opportunity_cards` (frozen snapshot).
- The live funnel is **not** auto-persisted — only the scheduler job output is.
- `pick_rescore` runs nightly: drift on the rating (not composite), 500-universe rank, D as a prior, forward-only from 2026-11-26, never in IST hours.

---

## 4. Cookbook recipes

### Recipe 1 — Run the screener pipeline end-to-end

```bash
py -3 tools/screener_pipeline.py
```

What happens:

1. NSE bhavcopy fetched (new zip format first, old CSV fallback)
2. Top ~5000 by traded value + two Chartink volume screeners (Darvas, Nimblr)
3. Dedup → 300d OHLCV via yfinance (.NS) + Nifty50 reference
4. Scored on Minervini (8 conditions) + TechnoFunda-Swing (6 conditions) + Elliott Wave
5. Colour-coded Excel exported: `Shortlist` summary + `EW Detail` sheet

**Known trap:** yfinance is unreliable for the latest session on smaller NSE names (silent stale quotes). The bhavcopy is the floor; yfinance bars are accepted only when strictly newer than the bhavcopy trade date.

### Recipe 2 — Assess one stock's business direction

CLI (touches network — fetches live statements):

```bash
py -3 tools/business_direction.py TITAN.NS
py -3 tools/business_direction.py TITAN.NS RELIANCE.NS --json assessment.json
```

Output per symbol:

```text
TITAN.NS: IMPROVING (score 78)  coverage 8/8
  Trajectory                72    STRONG      Rev YoY 25.0% vs 3Y CAGR 10.0% (+15.0pp)
  Valuation vs History      68    MODERATE    P/E 18.5x vs own 3Y median 22.0x (-15.9%)
  Earnings Quality          85    STRONG      FCF 120 vs net profit 100 (+20.0%)
  Capital Allocation        89    STRONG      ROCE +4.00pp YoY
```

Python (no network — pass already-fetched payloads):

```python
import sys; sys.path.insert(0, 'tools')
from business_direction import assess

res = assess("TITAN.NS", fundamentals=info, deep=deep, closes=closes)
# res = {
#   "symbol": "TITAN.NS",
#   "axes": {name: {score, verdict, drivers, missing, n_used, n_possible}},
#   "direction_word": "IMPROVING" | "STABLE" | "DETERIORATING" | None,
#   "direction_score": int | None,
#   "coverage": {"have": int, "total": int, "missing": [str]},
# }
```

**Conventions enforced:** missing → `None` never `50`; no master /100; coverage-honest `{have, total, missing}`.

### Recipe 3 — Render the business direction panel in Streamlit

The render lives in `tools/desk_pages/stock_panels.py` (added in PR #40). It reuses existing `rs` primitives — no new imports:

```python
from business_direction import assess
from desk_pages.stock_panels import render_business_direction_panel

assessment = assess("TITAN.NS", fundamentals=info, deep=deep, closes=closes)
render_business_direction_panel("TITAN.NS", assessment)
```

Visual language matches `render_fundamental_signals`: direction-word chip, coverage dial, one donut per axis, missing-inputs line, and an explicit "context, not a signal" caption.

### Recipe 4 — Read fundamental statements (deep dive)

```python
import sys; sys.path.insert(0, 'tools')
from fundamentals_deep import derive_fundamentals

deep = derive_fundamentals("TITAN.NS")
# deep = {
#   "symbol", "available", "annual", "quarters",
#   "revenue_cagr_3y", "profit_cagr_3y", "fcf", "fcf_negative_streak",
#   "debtor_days", "debtor_days_history", "roce", "roce_prev",
#   "eps_ttm", ...
# }
# Coverage: 8/11 fields resolved → deep["coverage"]
```

Honesty rules: missing is `None`, never a default; CAGR through a loss is undefined (`None`); coverage is a meter, not a quality score.

### Recipe 5 — Score business quality vs entry price (FR-2)

```python
import sys; sys.path.insert(0, 'tools')
from fundamental_score import score_all

result = score_all(symbol, fundamentals=info, deep=deep)
# Returns split: "business" (quality) vs "entry" (price) — never merged
# Six signal donuts + coverage dial + good-business/bad-entry split
```

### Recipe 6 — Run the SVP alert bot (Node)

```bash
# alert_watcher.js — SVP engine in Node, email delivery, blind-pass alarm
node alert_watcher.js
```

SVP engine (`session_volume_profile.js`): 7-factor BUY/SELL/trap-reversal, named-prior weights, two-tolerance rejection counting, direction-aware targets. **Unbacktested** — treat as context.

### Recipe 7 — Run a scheduled job

```bash
# Install once as Administrator
py -3 tools/install_task.ps1

# Registry lives in scheduler_core.py; jobs include opportunity_daily, filings_watch,
# daily_digest. The Opportunity Hub page shows persisted daily output.
```

---

## 5. Known traps & workarounds (read before debugging)

| Trap | Symptom | Fix |
| --- | --- | --- |
| **Stale Streamlit modules** (`streamlit-stale-module-trap`) | Edits to helper modules not reflected on :8501 | Verify on a fresh :8502 process; ask user to restart |
| **PWA service-worker cache** (`pwa-service-worker-cache`) | JS fixes never reach installed clients | `sw.js` served cache-first from fixed cache name → now network-first for code. Verify through the path the user loads, not a side port |
| **Timezone offset** (`machine-timezone-eastern`) | Local market-hours windows off by 9.5h vs NSE (IST) | Anchor to IST or use rolling windows; never trust local-date filters for NSE data |
| **yfinance stale quotes** | Missing/latest bar silently serves previous day | Bhavcopy is the floor; accept yfinance bar only if newer than bhavcopy trade date |
| **Nulls are calibration** (`investment-desk-not-trading-system`) | Measured nulls (B-19, B-34, B-43, B-44) look like failures | Judge results against coverage/filtering/context, not trading edge |

---

## 6. Conventions to keep when contributing

- **Stdlib only** in `business_direction.py` (`argparse`, `json`, `math`, `statistics`, `sys`, `typing`)
- **No new network calls** in computation modules — receive already-fetched payloads
- **Three-state scoring**: score / verdict / missing; missing → `None`, never `50`
- **Coverage-honest**: `{have, total, missing}` reported everywhere inputs are assessed
- **No master /100**, no BUY/SELL — context, not a signal
- **Tests**: synthetic payloads, check-based runner (`py -3 tools/test_*.py`), no pytest dependency
- **Run tests after any measurement**: `tools/claims_lint.py` (results land in wiki, never in citing code — lint after measurement)
- **Commit style**: conventional commits (`feat(business_direction): ...`), one logical change per commit

---

## 7. Troubleshooting quick reference

```text
Module import fails
  └─ Run from repo root: py -3 -c "import sys; sys.path.insert(0,'tools'); import <module>"

Streamlit shows old code after edit
  └─ Restart on a fresh port: py -3 -m streamlit run tools/dashboard_app.py --server.port 8502

NSE data looks stale / missing
  └─ Check bhavcopy date vs yfinance bar date; anchor to IST, not local date

assess() returns direction_word=None
  └─ All four axes missing → coverage.have=0. Expected when deep=None or partial.

PR review / security
  └─ Pre-commit security review may not complete (API 400); details in .claude/security/log.txt
```

---

## 8. Where the feature lives after PR #40

- **Computation:** `tools/business_direction.py` (+ `tools/test_business_direction.py`)
- **Render:** `tools/desk_pages/stock_panels.py` → `render_business_direction_panel()`
- **Spec:** `.internal/specs/2026-11-29-business-direction-panel-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-29-business-direction-panel.md`
- **Manual:** `docs/training-and-handover-business-direction-panel.md` (this cookbook's sibling)

---

*End of cookbook. This document is prose for humans — if you find a step that doesn't match the code, the code wins; file an issue or PR against the specific module.*

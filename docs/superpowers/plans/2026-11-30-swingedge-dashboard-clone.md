# SwingEdge Dashboard Clone — "my-dashboard" layout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Reproduce the SwingEdge `my-dashboard` presentation (https://www.swingedge.info/my-dashboard, blocked by Cloudflare during this session — built from the desk's own SwingEdge design docs in `trading-wiki/`) as a new desk page: header strip (`Screener / Sectors / Tools / More` dropdowns + top-right search), left sidebar (`PRE-BUILT SCANNERS` / `TODAY'S FOCUS` / `BOARDS & WATCHLISTS`), and a main content area with the selected scanner's title + Last Updated + Recently Viewed chips + Watchlist Command Center card + 3-column card grid of results (structure via sort order and tags, never a table — see memory `scanner-results-card-presentation`).

**Why:** No existing plan covers a unified SwingEdge dashboard page (`docs/superpowers/plans/` checked — none). The desk's Scanner Hub (`tools/dashboard_app.py:6808`) is already the closest analog (category-organized scanners + 3-column card grid + reasons/tags + ★/♥/↗/⊕ actions), but there's no single page combining header dropdowns + left scanner sidebar + main results area + Recently Viewed + Watchlist Command Center. Per the user's rule: GAP exists → clone the presentation.

**Architecture:** New extracted page `tools/desk_pages/swingedge_dashboard.py`, registered in `tools/desk_pages/__init__.py` PAGES as `"Swing Edge Dashboard"` → `"swingedge_dashboard"`. Lazy import via the existing `dpages.handles` / `dpages.render` dispatch (dashboard_app.py:9222-9223). Reuses `sc.SCANNERS`, `run_scanner`, `db.save_scanner_hit`, `db.add_watchlist_symbol`, `uit.DASHBOARD_BASE` links, `report_style` tokens. Card rendering is rebuilt inline in the new page (the Scanner Hub's `_render_scanner_card` lives in dashboard_app.py and importing that module runs the whole app — do not import it).

**Tech Stack:** Python 3.14, pandas, Streamlit 1.58.

**Global Constraints**
- Scanner results stay as cards (3-column grid), never a table — encode structure via sort order and tags only (memory `scanner-results-card-presentation`).
- No new data source: results come from running an existing scanner on the desk's universe (Full Market / Screener results / Watchlist / Index / Manual), exactly like Scanner Hub.
- No winner, no verdict on cards — context only (memory `investment-desk-not-trading-system`).
- The page must not slow down or break other pages: all heavy imports are lazy inside `render()`, per the `desk_pages/` rule (`__init__.py:50`).
- Runs tests with `C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe -m pytest` from `tools/`.

**Spec (what the clone reproduces, from the wiki SwingEdge docs)**
- Header strip: SwingEdge logo + dropdowns `Screener ▼ | Sectors ▼ | Tools ▼ | More ▼` + 🔍 search box (top right).
- Left sidebar (fixed-width beside main content):
  - PRE-BUILT SCANNERS — one row per scanner in `sc.SCANNERS` (grouped by category), active highlight on selection, ▶ run.
  - TODAY'S FOCUS — the same scanner list presented as today's focus picks.
  - BOARDS & WATCHLISTS — static rows: Today's Scanner Movers / Scanner Results / Community Watchlist / ETF Rotation Board.
- Main content area:
  - Selected scanner name + `Last Updated: <date>` stamp.
  - `Recently Viewed:` chips (symbols the user has opened/analyzed this session).
  - `Watchlist Command Center` card: ★ star any card to save setup (reuses the existing ★ save + Watchlist add).
  - `SCANNER RESULTS` card grid: `repeat(auto-fill, minmax(320px, 1fr))`, gap 20px; each card: stock-initial avatar + symbol + pattern badge + tags row + `WHY IT'S INTERESTING:` ✓ reason bullets + `Analyze Setup` action; header row carries score ring + external links (Chart, Analyzer, TradingView, Screener.in, Google Finance, X).

**Interfaces**
- `swingedge_dashboard.render()` — full page, no args. Called by `dpages.render("Swing Edge Dashboard")`.
- Internally: `_run_scanner(scanner_name, universe)` → list of card dicts (symbol, pattern_type, tags[], reasons[], score, filter_tags[]), sorted by score desc; `_render_card(card)` → inline HTML card + the four action buttons (★ save, ♥ watchlist, ↗ analyze, ⊕ roster).

---

> **Status 2026-12-03:** Tasks 1-4 shipped together in f5d3cb5 (one commit, not four). Verified end-to-end on a fresh :8502 server: Watchlist run (0-hit empty state), cached 2026-12-02 load renders the 3-column card grid, ⊕ adds to the roster (toast confirmed); ↗ / ★ / ♥ not clicked (★ and ♥ write to the live DB). Full tools suite green (2883 passed). Only Task 5 Step 2 (commit + push) remains.

### Task 1: Scaffold page + registration

**Files:**
- Create: `tools/desk_pages/swingedge_dashboard.py`
- Modify: `tools/desk_pages/__init__.py` (add `"Swing Edge Dashboard": "swingedge_dashboard"` to `PAGES`)

**Interfaces:**
- New module exposes `render()` only.
- `PAGES` entry so `dpages.handles` / `dpages.render` route to it.

- [x] **Step 1:** Create `tools/desk_pages/swingedge_dashboard.py` with header strip, left sidebar scanner picker, main area (title/updated/recently-viewed/watchlist-command-center/card grid), run handler wiring `run_scanner` over the chosen universe, and inline card rendering mirroring Scanner Hub's card (avatar, identity, tags, reasons, score ring, external links, ★/♥/↗/⊕ buttons).
- [x] **Step 2:** Register `"Swing Edge Dashboard": "swingedge_dashboard"` in `desk_pages/__init__.py` PAGES.
- [x] **Step 3:** Smoke-test the page imports and `render()` doesn't crash with no results (cold state: "Choose a scanner and click Run Scanner").
- [x] **Step 4:** Commit

```bash
git add tools/desk_pages/swingedge_dashboard.py tools/desk_pages/__init__.py
git commit -m "feat(desk): add Swing Edge Dashboard page cloning the my-dashboard layout"
```

### Task 2: Header + left sidebar (SwingEdge shell)

**Files:**
- Modify: `tools/desk_pages/swingedge_dashboard.py`

- [x] **Step 1:** Header strip: logo + `Screener | Sectors | Tools | More` dropdowns + top-right search box (reuse the `components/symbol_search` typeahead component pattern from `home_layout.py` `_search_component`, falling back to a plain text box).
- [x] **Step 2:** Left sidebar: three sections — PRE-BUILT SCANNERS (all `sc.SCANNERS` rows with ▶ run, active highlight), TODAY'S FOCUS (same list), BOARDS & WATCHLISTS (static rows).
- [x] **Step 3:** Wire selection → `st.session_state["sd_scanner"]`; ▶ → run handler.
- [x] **Step 4:** Commit

```bash
git add tools/desk_pages/swingedge_dashboard.py
git commit -m "feat(desk): Swing Edge Dashboard header + left sidebar scanner shell"
```

### Task 3: Main results area + card grid

**Files:**
- Modify: `tools/desk_pages/swingedge_dashboard.py`

- [x] **Step 1:** Main area: selected scanner name + `Last Updated` stamp + `Recently Viewed` chips (session symbols) + `Watchlist Command Center` card.
- [x] **Step 2:** 3-column card grid (`st.columns(3)` like Scanner Hub) rendering each hit as an inline HTML card: avatar (symbol initial), symbol + pattern badge + tags row, `WHY IT'S INTERESTING:` ✓ reasons, score ring + external links in header row.
- [x] **Step 3:** Four action buttons per card (★ save hit, ♥ add to watchlist, ↗ open in Stock Analyzer, ⊕ add to Analyzer roster), mirroring Scanner Hub (`dashboard_app.py:3699-3726`).
- [x] **Step 4:** Empty/loading states (no run yet / no matches / run in progress).
- [x] **Step 5:** Commit

```bash
git add tools/desk_pages/swingedge_dashboard.py
git commit -m "feat(desk): Swing Edge Dashboard results card grid + actions"
```

### Task 4: Universe selection + run + navigation

**Files:**
- Modify: `tools/desk_pages/swingedge_dashboard.py`

- [x] **Step 1:** Universe picker: Full Market (Bhavcopy) / Screener results / Watchlist / Index / Manual symbols, reusing Scanner Hub's universe sources (`cached_fetch_bhavcopy_universe`, `screener_results`, `db.get_watchlist`, `nu.symbols`, manual text area).
- [x] **Step 2:** Run handler: `run_scanner(selected_scanner, universe, fetch_fn)` with benchmark (Nifty 50) for RS; store results in `st.session_state["sd_results"]`; handle cache load from `db.get_scanner_run_dates` / `db.get_scanner_run`.
- [x] **Step 3:** Nav buttons on cards switch `current_page` to Stock Analyzer with `sa_symbol_override` (Scanner Hub pattern).
- [x] **Step 4:** Register the page in the sidebar nav `PAGE_GROUPS` / `PAGE_BLURBS` in `dashboard_app.py` so it's reachable from the desk nav (add to "Screening" group).
- [x] **Step 5:** Run the page end-to-end in the browser: run a scanner, confirm cards render and ★/♥/↗/⊕ work.
- [x] **Step 6:** Commit

```bash
git add tools/desk_pages/swingedge_dashboard.py tools/dashboard_app.py
git commit -m "feat(desk): Swing Edge Dashboard universe, run, and nav integration"
```

### Task 5: Verify + finish

- [x] **Step 1:** Run any existing desk test suites touching `desk_pages/` / `dashboard_app.py` to confirm no regressions.
- [ ] **Step 2:** `git status` review, commit any remaining changes, push the branch `feat/pa-pdf-and-yf-breakouts`.

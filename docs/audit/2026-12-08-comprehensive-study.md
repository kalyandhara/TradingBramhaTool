# Trading Bramha — Comprehensive Study: Unslop, Workflow Unification, Mobile Publishing, Security

**Date:** 2026-12-08 · **Scope:** the whole repo — `tools/` desk (Streamlit :8501), chart server/PWA (Flask :5001), Dash SBC app (:8050), Node breakout scanner, 14 Windows scheduled jobs, all SQLite stores, and the path to a published mobile app.
**Baseline:** working tree at `504861d` (master). Builds on `docs/audit/2026-11-23-enterprise-audit.md`; where that audit's findings were since fixed, this doc says so and does not re-litigate them.
**Method:** read-only code and repo inspection, plus the Nov-23 audit's live measurements. Nothing was executed against the live desk.

---

## 0. Executive summary

Trading Bramha is a genuinely capable research desk with an unusual asset most projects lack: **every scanner carries its own measured-edge annotation** (48+ scanners in `scanner_templates.py`, each with pre-registered test results, p_rot, n, and an explicit "attention list / never votes" verdict). The problem is not intelligence — it is **plumbing**:

1. **The scanners are loosely coupled by convention, not by contract.** At least five separate execution paths can run the same scanner family (`scanner_daily_runner.py`, `scanner_batch_runner.py`, `screener_pipeline.py`, `backtest_all_scanners.py`, and the interactive Scanner Hub page), each with its own universe builder, fetch strategy, and output sink. Results land in different stores (`scanner_run_cache` table, `scanner_daily_*.json` files, `daily_opportunities`, Excel exports) with no single schema or provenance record.
2. **The desk is a monolith in active decomposition.** `dashboard_app.py` is ~11.3k lines (was 11,862 on Nov 23); 19 pages have been extracted to `desk_pages/` (8.5k lines) and routed through a `PAGES` registry, but ~8 pages still live inline in the monolith (`Home`, `Watchlist`, `Opportunity Hub`, `Scanner Hub`, `Stock Analyzer`, `Sector Map`, `Breakout Scans`, `Predictive Analysis`→redirect). Every Streamlit interaction re-executes the whole script — the single biggest performance cost.
3. **Performance debt is measured but mostly unaddressed.** Job durations are known (hidden_treasures avg 956s, worst 51min; snapshot_refresh 339s avg; daily_scanner 280s avg). Desk render latency was never profiled; the one live QA datapoint is Home at ~4.5s to networkidle, and the Scanner Hub body was observed dying mid-render (S-1/S-2 in `tools/SCANNER_HUB_BACKLOG.md`).
4. **Security posture improved since Nov 23 but is not publishable.** The S1 static-file exposure is fixed (`chart_server.py:52` now `static_folder=None`); secrets.toml is untracked (only `.example` in git). Remaining: no working auth anywhere, desk still binds 0.0.0.0, plaintext secrets still in `trading_bramha.db`, pickle snapshot deserialization, Werkzeug dev server.
5. **Mobile is closer than it looks — and further than it seems.** `chart_server.py` already ships a real PWA (manifest, `sw.js`, icons, cache strategy — lines 386–549) that any LAN device can "install". That is the correct foundation. What is missing for store publishing is auth, a production server, a defined API surface, and a store-compliance pass.

**Bottom line:** the recommended end-state is one **scan pipeline** (universe → scan → plan coverage → confluence → opportunity → alert/digest), one **read API** (the chart server grown into it), one **auth layer** in front of both, and the existing PWA as the mobile client — published via TWA (Android) first, with iOS as a later decision. Details and phasing in §7–§9.

---

## 1. Performance audit

### 1.1 What is measured (from Nov-23 `job_runs` analysis, still the best data available)

| Job | Avg | Max | Verdict |
|---|---|---|---|
| hidden_treasures_daily | 956 s | 3,074 s | Profile with py-spy; likely per-symbol fundamental fetches |
| snapshot_refresh | 339 s | 658 s | Also runs as a daemon thread inside the desk at startup |
| daily_scanner | 280 s | 548 s | Can overrun into opportunity_daily (+5 min offset) |
| opportunity_daily | 203 s | 444 s | Depends on scanner output; no enforced ordering |
| rec_audit | 124 s | 511 s | OK |

### 1.2 Confirmed structural costs

| # | Cost | Evidence | Severity |
|---|---|---|---|
| PF-1 | **Whole-script rerun per interaction.** ~11.3k-line `dashboard_app.py` + imports re-execute on every widget event; 19 `desk_pages` modules help organization but not rerun cost. | Streamlit execution model; monolith ratchet test | High |
| PF-2 | **61/62 `st.cache_data` without `max_entries`** — per-symbol keys accumulate until TTL. | Nov-23 audit P5 | Medium |
| PF-3 | **Serial per-symbol yfinance loops** in sector data and fundamentals paths; one global `threading.Lock` in `data_source.py:150` serializes every chart-server fetch too. | `dashboard_app.py:2103-2110`; `data_source.py:150,190-193` | Medium-High |
| PF-4 | **Oversized downloads**: 730 days hourly bars for the timeframe board; `period="max"` for daily. | `dashboard_app.py:2150-2172` | Medium |
| PF-5 | **732 MB file cache + live SQLite WALs inside OneDrive** — every write triggers sync; cache includes `cardinality_deep` (202 MB), `multibagger_bars` (81 MB). | `du`; Nov-23 P16 | Medium |
| PF-6 | **No negative cache** for dead symbols (`BAGMANE.NS` logged 613 times); dead tickers retried 3× per request. | `data_source.py:187-200` | Medium |
| PF-7 | **28 MB unrotated `pipeline.log`**, written on the desk render path for every yfinance error. | `screener_pipeline.py:106-110` | Low-Medium |
| PF-8 | **Two Python interpreters** (desk on Python314 `Programs\`, jobs on `pythoncore-3.14-64`) with different yfinance (1.4.1 vs 1.6.0); `requirements_pipeline.txt` demands `streamlit>=1.64.0` which neither satisfies. Same symbol can score differently live vs in a nightly snapshot. | pip list; Nov-23 F-11 | High (correctness, not just perf) |
| PF-9 | **Pickled+zlib snapshots in the hot 65 MB DB** — deserialization cost and the F-36 pickle-RCE surface in one. | `snapshot_store.py:41,93-94` | Medium |
| PF-10 | **PWA serving is static-optimized already** (hash-named webp, `Cache-Control` forever on assets, `sw.js` route precedence documented at `chart_server.py:475-549`) — good bones; but runs on Werkzeug dev server. | `chart_server.py:1891` area | Medium |

### 1.3 Not yet measured — the gaps to close first

- **Desk page-level latency.** No profiler has ever timed a page render. Method: `python -X importtime`, `st.write(time.perf_counter())` probes per page block, or Streamlit's built-in `st.profiling`/browser Performance panel. Do this before optimizing PF-1 — the 4.5s Home load may be dominated by one uncached fetch, not the monolith itself.
- **Chart API p95 under concurrency.** `ab -c 4 http://localhost:5001/api/ohlcv?...` vs c=1 to quantify the global-lock serialization (P1).
- **Memory growth** over a full desk session (P5's real cost).
- **OneDrive sync contention** during the 16:10–17:45 ET job window (P16).

### 1.4 Performance recommendations (ordered by leverage)

1. **Rerun-cost attack (biggest lever):** move each remaining inline page to `desk_pages/` (the registry pattern already exists — `desk_pages/__init__.py` `PAGES` dict + `handles()`), and convert the heaviest Home widgets to `st.fragment`/`st.cache_data` with explicit `max_entries`. Target: Home < 1.5s, Scanner Hub interactive < 500ms.
2. **One interpreter.** Pick `Python314\python.exe`, install `requirements_pipeline.txt` + `requirements_dev.txt` into it, repoint all 14 `.bat` files (they hard-code `pythoncore-3.14-64`), delete the second env. Ends the yfinance drift *and* halves the "works here" debugging surface.
3. **Batch the serial fetches.** Multi-ticker `yf.download` for sector data; negative-cache dead symbols (24h TTL) in `data_source.py`.
4. **Move caches out of OneDrive.** Redirect `tools/cache/` and the DB WAL checkpoint path to a local non-synced dir via `cache_paths.py` (it already centralizes `CACHE_ROOT`); keep only the DB itself synced or, better, back it up nightly instead (see §5).
5. **Bound every cache.** Add `max_entries` to all `st.cache_data` calls (ratchet-test it, same pattern as the monolith ratchet).
6. **Job-level:** profile hidden_treasures with py-spy first; enforce the EOD chain (§4) which removes the overlap waste; add per-job timeouts.

---

## 2. Design audit

### 2.1 What exists today

- **Desk (Streamlit):** warm custom theme in `.streamlit/config.toml` (orange primary `#ea580c`, Segoe UI stack, 15px base, dataframe header tokens) — deliberately "ScreeningMantis craft, our palette" per the comments. `tools/columns.py` + `report_style` are the shared styling layer. Recent git history shows a real a11y pass (WCAG AA contrast, labelled inputs, theme-aware chart colors).
- **Page architecture:** `desk_pages/` is a proper extraction — 19 modules, lazy `importlib` per page, a `PAGES` registry, and a documented ratchet preventing pages from re-importing the monolith (`cd7d3bd`, `560847d`). The remaining inline pages are the debt.
- **Chart tool:** a hand-built HTML/JS chart (`chart_dashboard.html`, `chart_drawings.js`, `chart_lift.js`, `adx_di.js`, watch rail, symbol search components in `tools/components/`) served by Flask — this is effectively a bespoke web app already, and the PWA shell makes it installable.
- **Dash app** (`dash_trading_dashboard.py`, 2.3k lines): the SBC/astro dashboard — a third UI stack in the same repo, launched only by `start.bat`.

### 2.2 Design findings

| # | Finding | Evidence | Severity |
|---|---|---|---|
| D-1 | **Three UI stacks, two servers, three launchers** for what is one product. Streamlit desk + Flask chart PWA + Dash SBC. Each has its own theme, nav model, and auth story (none). | `start.bat`, `start_desk.bat`, `launch.json` | High (strategic) |
| D-2 | **Monolith remainder.** ~8 pages still inline; `dashboard_app.py` guards itself with a ratchet (11,900-line ceiling) rather than shrinking — the ratchet stops growth, it doesn't reduce rerun cost. | `test_monolith_ratchet.py`; page blocks at `dashboard_app.py:5438-9027` | High |
| D-3 | **Scanner Hub body-fragility pattern.** `SCANNER_HUB_BACKLOG.md` documents the page dying between `st.subheader` and first widget because `help_panels.render()` / `scanner_plans.render()` exceptions kill the whole page. Any `desk_pages` module that raises takes down its entire page with no error boundary. | backlog S-1/S-2; `dashboard_app.py:6809-6810` | Medium-High |
| D-4 | **Design tokens exist but are split.** Theme lives in TOML + `report_style` + `columns.py` + inline CSS in chart_dashboard.html — four sources that can drift (the config comments already warn "change them in both places or not at all"). | `.streamlit/config.toml` comments | Medium |
| D-5 | **Mobile UX is accidental.** The PWA exists, but Streamlit pages are desktop-layout; the chart tool is the only genuinely mobile-shaped surface. There is no responsive audit of desk pages. | — | Medium |
| D-6 | **`frontend-design` skill is available but unused** — the repo's own `.agents/skills/frontend-design` could drive a proper design-system pass. | `.agents/skills/` | Opportunity |

### 2.3 Design recommendations

1. **Finish the `desk_pages` extraction** — it's the designed-for path; each extraction also isolates page failures (fix D-3 by wrapping `dpages.render()` per-page in try/except with an in-page error card, not a dead page).
2. **One nav, one shell.** Decide the product surface: the desk (Streamlit) is the daily driver; the chart PWA is the mobile surface; the Dash SBC app should be evaluated for merge or retirement (`sbc_app.py` is already dead code per `start_desk.bat` B-84). Recommend: **retire Dash + sbc_app into desk pages or the PWA**, leaving two surfaces max.
3. **Adopt a single token source.** Generate the chart tool's CSS variables and the Streamlit theme from one `tokens.json`/Python module; the config.toml comment already identifies this as a known drift risk.
4. **Mobile-first pass on the PWA only.** Don't try to make Streamlit mobile — invest in the chart server's PWA (it already has watch rail, symbol search, drawings) as *the* mobile app shell. Add a scanner-results view and opportunity feed to it (§4, §6).

---

## 3. Workflow audit — the loosely coupled scanners

### 3.1 The coupling map (as it actually exists)

```
UNIVERSE                     SCAN                         PLAN/COVERAGE              SCORE/CONFLUENCE           OUTPUTS (disconnected)
─────────                    ────                         ──────────────              ────────────────          ──────────────────────
bhavcopy top-N ──┐                                                                                                    
screener.in ─────┼─► scanner_daily_runner.py ──► scanner_run_cache (DB) ──► Scanner Hub page (desk)
watchlists ──────┤        (nightly job)              + scanner_daily_*.json
manual pick ─────┘                                        │
                                                           ▼
                          screener_pipeline.py ──► Excel exports (colour-coded) ──► ??? (file, no consumer found)
                                                           │
                          scanner_batch_runner.py ──► batch_status / logs ──► Scheduler Hub reads job_runs
                                                           │
                          backtest_all_scanners.py ──► backtest harness (offline, uses scanner_plans census)
                                                           │
                          swing_screener.py / growth_screen.py / value_screen.py / svp_screen.py ──► individual pages/jobs
                                                           │
                          opportunity_daily.py (_FetchRouter shared with scanner_daily_runner)
                                │
                                ▼
                          daily_opportunities table ──► Opportunity Hub page ──► daily_digest_email ──► Gmail
                                                           │
                          rec_audit_job.py ──► reports/audit/*.md ──► Recommendation Audit page
```

### 3.2 The five couplings that are "loose" today

| # | Loose coupling | Evidence | Failure mode |
|---|---|---|---|
| W-1 | **No single scan contract.** `scanner_templates.SCANNERS` (58 entries, dict with `fn`/`description`/`category`) is the registry, but `scanner_daily_runner`, `scanner_batch_runner`, `backtest_all_scanners`, and the Hub page each call scanners with different frame sources, benchmark args, and hit shapes. | `scanner_templates.py:9629`; `scanner_daily_runner.py` header warns scores aren't comparable across scanners | A scanner works in the Hub but silently no-ops in the nightly job, or vice versa |
| W-2 | **Two universes, two caches.** Nightly runner writes `scanner_run_cache` + JSON; interactive Hub writes the same table via `db.save_scanner_run` but reads cached runs through `get_scanner_run_dates` — the backlog confirms the render path was unreachable (S-1/S-2), so "cached results" may have been dead for weeks. | backlog S-3; `dashboard_app.py:7048-7064` | Operator sees stale or empty results and can't tell which run produced them |
| W-3 | **Plan coverage is measured but not enforced.** `scanner_plans.py` census: 16 of 48 scanners carry full entry/stop/target; 31 carry NONE; BILATERAL is a deliberate third state. `opportunity_daily` and the Hub don't gate on plan coverage — a NONE scanner's hits flow into confluence voting surfaces unless the scanner self-declares `PIPELINE_EXCLUDED`. | `scanner_plans.py` docstring; `scanner_templates.py` category comments | Attention-list scanners contaminate scored output; the census is advisory, not structural |
| W-4 | **Job ordering by clock offset, not dependency.** scanner(16:15) → opportunity(16:20) → snapshot/sentiment(16:30) → treasures(16:45) → growth(17:10) → rec_audit(17:30) → digest(17:45). Scanner avg 280s can still be running when opportunity starts; catch-up days fire all at once. | Nov-23 Report 5.2, F-14 | Digest reads half-written opportunity data; races on catch-up |
| W-5 | **Freshness signals measure the wrong thing.** Ribbon batch-age reads `pipeline.log` mtime (which desk yfinance errors move); `is_stale` assumes a 16:00 *local* close on an ET machine (wrong ~11h/day); no NSE holiday calendar anywhere. | Nov-23 F-06, F-08, F-10 — **verify still open**; `snapshot_store.py:290-310` | Operator trusts "LIVE"/"fresh" badges that lie |

### 3.3 The workflow that should exist (target state)

```
┌──────────────────────────────────────────────────────────────────────────┐
│  ONE PIPELINE: eod_chain (sequential, audited, session-dated)             │
│                                                                          │
│  session_date (IST, holiday-aware) ──► universe build (bhavcopy+NSE cal)  │
│        │                                                                 │
│        ▼                                                                 │
│  scan_all(universe) ──► ScanResult{scanner_id, symbol, plan?, edge_class} │
│        │                    ▲ one fetch router, one frame cache           │
│        │                    │ plan_coverage enforced: NONE scanners       │
│        │                    │   route to attention surface only          │
│        ▼                    ▼                                             │
│  confluence_score ──► daily_opportunities (idempotent per session_date)   │
│        │                                                                 │
│        ├──► digest (sent-marker per session_date; ONE task)              │
│        ├──► scanner_run_cache (what the Hub renders)                     │
│        └──► alerts/watch triggers (alert_watcher reads same store)       │
└──────────────────────────────────────────────────────────────────────────┘
              │                                    │
              ▼                                    ▼
   Desk pages read models, not jobs      PWA/mobile reads the same API
   (desk_pages/*)                        (chart_server grown into read API)
```

Key structural moves:

1. **One `ScanResult` schema** — every scanner returns the same shape (symbol, plan fields or explicit `plan=None` + `edge_class` ∈ {MEASURED_EDGE, ATTENTION, BILATERAL, PIPELINE_EXCLUDED}). `scanner_plans` census becomes a *runtime* gate, not a report.
2. **One runner.** `scanner_daily_runner` absorbs `scanner_batch_runner` and the Hub's "run" path — same `_FetchRouter`, same cache, same provenance (`run_id`, `session_date`, universe spec). Interactive runs and nightly runs write identical rows, distinguished by `trigger_source`.
3. **Sequential chain.** One `eod_chain` job (or a Task Scheduler job with explicit dependencies) runs scanner → opportunity → snapshot → digest in order; removes F-14 races and the catch-up stampede (P12) by design.
4. **Session-date clock.** One `nse_calendar` + `now_ist()`/`session_date()` module used by jobs, `is_stale`, alert_watcher gating, and the ribbon. This single change fixes F-08, F-10, F-12 together — it's the highest-leverage workflow fix.
5. **Kill the duplicate digest** (F-05) and give `daily_digest_email` a sent-marker keyed on session_date.

---

## 4. Security & authentication audit

### 4.1 State since the Nov-23 audit (verified in tree)

| Nov finding | Status now |
|---|---|
| F-01 chart server serves all of `tools/` | **Fixed** — `static_folder=None` (`chart_server.py:46-52`), explicit routes only |
| F-04 secrets.toml tracked in public repo | **Fixed** — `git ls-files` shows only `secrets.toml.example`; local `tools/.streamlit/secrets.toml` is git-ignored (`check-ignore` confirmed) |
| Desk sign-in is decorative | **Still open** — sign-in "unlocks NOTHING"; desk binds 0.0.0.0:8501 with write + schtasks actions |
| F-02 plaintext secrets in DB | **Still open** — `settings` table holds Gmail app password + screener session cookie |
| F-36 pickle snapshot RCE | **Still open** — `snapshot_store.py` `pickle.loads` on DB blobs |
| No auth on either HTTP surface | **Still open** — plain HTTP, 0.0.0.0, no session layer |

### 4.2 What "full security and authentication" means for this app

The threat model shifts the moment this becomes a *published mobile app*: today the exposure is "anyone on the LAN/tailnet"; after publishing it's "the internet + app-store review + credential stuffing." Design for the latter now.

**Recommended auth architecture (decision: D-A below):**

```
                 ┌─────────────┐
  PWA/mobile ───►│  API layer  │──► read models (scan results, quotes, plans)
  Desk ─────────►│  (Flask/    │──► write actions (portfolio, alerts, watchlists)
                 │   future    │
                 │   FastAPI)  │
                 └──────┬──────┘
                        ▼
                 Identity provider
                 (Supabase Auth / Auth0 / Clerk — managed,
                  email+password, TOTP MFA, OAuth later)
```

- **Managed IdP, not hand-rolled.** Email+password with bcrypt + TOTP MFA + refresh-token rotation is a solved problem; buying it (Supabase free tier is enough at this scale) avoids the exact bug class this codebase keeps hitting (decorative auth gates). Streamlit supports this via OIDC (`streamlit-oauth`) or a token gate; the PWA uses the IdP's JS SDK directly.
- **Secrets out of SQLite.** `keyring`/Windows Credential Manager for the Gmail app password and screener cookie (Nov-23 E4). Rotate both — they've been plaintext in a synced folder.
- **Replace pickle snapshots** with JSON/Parquet (F-36). This is also a performance win (PF-9).
- **Per-user data isolation.** The moment there are accounts, `trading_bramha.db`'s single-user tables (positions, watchlists, alerts) need a `user_id` column or per-user DB files. Decide *before* the schema calcifies — retrofitting auth onto a single-tenant schema is the classic rewrite.
- **Bind policy:** desk + chart server default to `127.0.0.1`; LAN/PWA access only via the authenticated API or an explicit `--lan` flag. For mobile publishing this becomes moot — the app talks to a hosted HTTPS endpoint, not the PC.
- **Transport:** the PC-hosted version stays HTTP-on-LAN behind auth is *not* acceptable for publishing; the hosted API must be HTTPS (managed host gives this free). mTLS or signed requests are unnecessary at this scale.
- **App-store security basics:** certificate pinning optional; more important — no secrets in the APK/IPA bundle (the PWA has none today, keep it that way), remote data only over TLS, biometric gate for order-adjacent actions if any are ever added (today: none — keep it that way; this is a research tool, not a broker).

### 4.3 Decision D-A (needs your call)

| Option | Effort | Fit |
|---|---|---|
| **A1. Managed auth + hosted API** (Supabase/Fly.io/Railway + Postgres) | M | Required for real publishing; enables multi-device, works when PC is off |
| A2. Tailscale-only private access, no public app | S | Keeps everything local; "mobile app" = PWA on tailnet — no store presence |
| A3. Public app, auth later | — | **Not recommended.** Publishing without auth exposes portfolio data and write APIs |

**Recommendation: A1**, phased — auth + hosted read API first (§7 Phase 2), store publishing last (§7 Phase 3). A2 is a valid *interim* if publishing slips.

---

## 5. Mobile app publishing path

### 5.1 What already exists

`chart_server.py` is a real PWA: `manifest.webmanifest`, `sw.js` with hash-named asset caching, icons, iOS/Android meta tags (`chart_dashboard.html:7-13`), a mobile-shaped chart UI with watch rail and symbol search. This is ~60% of a mobile app already. The gap is everything around it.

### 5.2 Publishing options

| Path | What it is | Effort | Verdict |
|---|---|---|---|
| **M1. PWA only** ("Add to Home Screen") | Already works on LAN; needs HTTPS + auth + hosting to work publicly | S | Do this first regardless — it's the MVP |
| **M2. TWA → Play Store** (Bubblewrap) | Wraps the PWA as a Trusted Web Activity; Play Store listing, ~1 day of setup once the PWA is hosted+authed | S-M | **Recommended first store.** Cheapest path to "published app" |
| **M3. Capacitor wrapper → Play Store + App Store** | Native shell around the same web UI; access to push notifications, biometrics, offline storage | M | Phase 2 — needed for real push alerts (price alerts currently only exist in the JS watcher) |
| **M4. Native rewrite (React Native/Flutter)** | — | L | **Not recommended.** The UI is already web tech; a rewrite buys nothing at this stage |

### 5.3 What the mobile app actually needs (feature parity, not parity for parity's sake)

From the `replica/` research (`feedback.md`, `fixes.md` — Screener.in user complaints): the top user demands are **explainability** ("how is this calculated?" — 23 posts), **correct numbers**, **watchlist with results-tracking columns**, and **historical valuation**. Trading Bramha already beats Screener on explainability by design (every scanner documents its measured edge; `scanner_plans` makes plan coverage explicit). The mobile MVP should ship:

1. **Today/EOD scan results** — the scanner_run_cache feed, filterable, with each hit's plan (entry/stop/target) and edge class visible.
2. **Watchlist** — read + add/remove (the one write action worth shipping early).
3. **Chart + alerts** — already exists in the PWA; add push via Capacitor later.
4. **Digest on demand** — the daily opportunity shortlist.
5. **Explainability panel** — per-scanner "why this fired / what's the measured edge" — this is the differentiator the research says users beg for.

Explicitly **not** in v1: portfolio P&L tracking, broker integration, any order placement. This is a research desk; keeping write surface small is both a product and a security decision.

### 5.4 Store compliance checklist (when M2/M3 happens)

- Privacy policy + data-safety form (Play) / privacy nutrition label (Apple) — you're storing emails, watchlists, portfolio-ish data.
- Account deletion path (store requirement).
- No financial-advice claims in listing copy — "research scanner" framing, consistent with the repo's "context, not a signal" philosophy.
- HTTPS everywhere, auth on every endpoint, no secrets in bundle.

---

## 6. The "unslop" agenda — concrete removals

"Unslop" here means: dead code, duplicate paths, stale docs, and decorative safety that isn't. Ordered list:

| # | Slop | Action |
|---|---|---|
| U-1 | `tools/sbc_app.py` — "launched by nothing" (B-84) | Archive or delete |
| U-2 | `dash_trading_dashboard.py` + `start.bat` — third UI stack | Merge into desk/PWA or retire; pick one SBC surface |
| U-3 | `screener_pipeline.py` as pipeline — scheduled task gone, but import still configures root logging that corrupts the ribbon freshness signal | Move `basicConfig` under `__main__`; archive the Excel-export path or give it a consumer |
| U-4 | Generated-code history — `scanner_daily_runner` docstring records the f-string-generated `.py` that rotted for months | Already fixed; keep the "checked in, not generated" rule as a lint (`claims_lint`-style test exists — extend it) |
| U-5 | Duplicate digest task `TradingBramha_DailyDigest` (underscore) — daily incl. weekends, unaudited, no idempotency | Unregister; add sent-marker (F-05) |
| U-6 | `install_task.ps1` — stale (wrong user path `C:\Users\dhara`, unregistered task, wrong-time comment) | Delete |
| U-7 | 13 orphan non-research modules + `*_study.py`/`*_backtest.py` one-offs mixed into `tools/` | Move research to `research/`; verify orphans by hand-run first |
| U-8 | README.md describes a planned React/FastAPI/Postgres app that was never built — actively misleading | Rewrite to describe the actual system (this doc's §3 diagram is the start) |
| U-9 | `reports/` vs `output/` vs `raw/` vs `data/` vs `tools/cache/` — five data dirs with unclear ownership | One `data/` layout doc + `cache_paths.py` as the single resolver |
| U-10 | `pipeline.log` 28 MB unrotated + logs written on render path | Rotating handler; move yfinance error logging off the render path |
| U-11 | Decorative auth gate (`_auth_check` fallback password) | Remove until real auth (D-A) lands — a fake gate is worse than none |
| U-12 | `tools/demo_*.xlsx`, 0-byte `swing_pipeline.log`, `streamlit_run.log` from June | Delete |

---

## 7. Phased roadmap (recommendation → decision)

### Phase 0 — Stop the bleeding (days, no design needed)

- Verify & close the Nov-23 quick wins that are still open: secrets rotation, `is_stale`/ribbon fixes, duplicate digest removal, `intraday_update` into `job_audit`, pickle→JSON snapshots, `astro_trading` NameError, ruff F401/F841 sweep.
- Fix Scanner Hub body-fragility (try/except around help/plans render) — backlog S-1/S-2.
- **Decision needed:** confirm the Nov-23 beads (filed in `SBC_Tool` tracker) status — several may already be closed.

### Phase 1 — One pipeline, one clock (1–2 weeks)

- `nse_calendar.py` + `session_date()`/`now_ist()` module; adopt in jobs, `is_stale`, alert_watcher, ribbon.
- `eod_chain` sequential job; job_audit start-row + timeout + UTC.
- `ScanResult` schema + plan-coverage runtime gate (scanner_plans census → enforcement).
- Unify `scanner_daily_runner` / `scanner_batch_runner` / Hub-run onto one runner + one cache.
- Single interpreter + lock file.

### Phase 2 — Security + API substrate (2–4 weeks)

- Decision D-A (recommend A1: managed auth + hosted API).
- Secrets → Credential Manager; rotate Gmail password + screener cookie.
- Grow `chart_server.py` into the read API: `/api/scans`, `/api/watchlist`, `/api/quotes`, `/api/opportunities` — all auth-gated, all session-dated.
- Per-user schema decision (`user_id` everywhere) **before** any second user touches it.
- HTTPS hosting (Fly.io/Railway/Render — the DB is SQLite; Litestream or move to Postgres when multi-user lands).

### Phase 3 — Mobile publishing (parallel with Phase 2 tail, ~2–3 weeks)

- PWA hardening: auth flow, offline shell, push-via-service-worker where possible.
- Bubblewrap TWA → internal Play testing track → production listing.
- Capacitor evaluation for push notifications + biometric lock.
- Store assets: icon set from existing manifest icons, screenshots, privacy policy, data-safety form.

### Phase 4 — Desk consolidation & design system (ongoing)

- Finish `desk_pages` extraction; per-page error boundaries.
- Single token source for Streamlit theme + chart CSS.
- Retire Dash SBC app (`sbc_app.py` already dead; `dash_trading_dashboard.py` decision in Phase 0/1).
- Performance pass per §1.4 once page-level profiling exists.

---

## 8. Decision register (things only you can decide)

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D-1 | Hosting model | A1 managed cloud / A2 tailnet-only / A3 local+PWA | **A1** for publishing; A2 acceptable interim |
| D-2 | Identity provider | Supabase / Auth0 / Clerk / self-hosted | **Supabase** (free tier, Postgres included, auth+DB in one) |
| D-3 | Dash SBC app fate | merge into desk / retire / keep | Evaluate usage; lean **retire** (third stack, one launcher, no auth story) |
| D-4 | Multi-user scope | single-user with auth / true multi-tenant | Ship auth + `user_id` schema now; multi-tenant UI later — don't pay for tenancy you don't use |
| D-5 | Scanner count governance | keep adding scanners / cap at N with edge-evidence bar | The repo already self-enforces (pre-registered tests, PIPELINE_EXCLUDED); formalize: **no scanner registers without a plan + a measured-edge verdict** — the census shows 31 NONE-plan scanners that should be triaged |
| D-6 | iOS | Capacitor → App Store / Android-only first | **Android first** (TWA is trivial); iOS needs Apple Developer ($99/yr) + Capacitor anyway |

---

## 9. Scorecard (this audit's honest assessment)

| Dimension | Score | vs Nov-23 | Notes |
|---|---|---|---|
| Security | 35 | ↑ from 20 | S1 static exposure + secret tracking fixed; auth still absent, secrets still in DB, pickle still live |
| Workflow integrity | 55 | ≈ 59 | Clock/calendar fixes still pending; pipeline unification would take this to ~80 |
| Performance | 50 | unscored→scored | Job durations known; desk latency unmeasured; monolith rerun is the ceiling |
| Design/UI | 55 | new | Real theme + a11y progress + PWA bones; three stacks and monolith remainder hold it back |
| Mobile readiness | 40 | new | PWA exists and is installable; no auth, no hosting, no store presence |
| Code health | 55 | ↑ from 50 | desk_pages extraction working; 521 tools modules still need the research/ split |
| Documentation | 45 | ↓ risk | README describes a fictional architecture; audit docs are excellent but contradictory to it |

**The one-paragraph version:** Trading Bramha's scanners are already unusually honest (every one carries its measured edge), which makes it a *credibly* publishable product — users beg for exactly this explainability. What's missing is not more features but **plumbing**: one pipeline instead of five, one clock instead of three, one auth instead of none, and one mobile shell (the PWA you already have) instead of three desktop UIs. Do Phase 0–1 before any store work; the security work in Phase 2 is what makes publishing safe rather than reckless.

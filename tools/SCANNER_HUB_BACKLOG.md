# Scanner Hub — Bug & Performance Backlog (Home › Screening › Scanner Hub)

## Confirmed (observed in live QA, :8503)

| # | Observation | Evidence |
|---|-------------|----------|
| S-1 | **Scanner Hub header renders, body vanishes** — "Scanner Hub" subheader + caption show, but "Run Scanner", "Run mode", "Single scanner", "Pipeline — all scanners", "Load Market Universe", "Cached results" all absent from DOM | Playwright: "Scanner Hub" FOUND; all body markers NOT FOUND |
| S-2 | **Page terminates abruptly mid-render** — an exception between `st.subheader("Scanner Hub")` (line 6804) and the first body widget kills the rest of the page; nothing after it draws | Same QA run — DOM stops at subheader |
| S-3 | **Home page load is slow (~4.5s to networkidle)** — before any Scanner Hub interaction | Playwright: 4473 ms |

## Likely root causes (code review, to verify)

**S-1/S-2 — abrupt termination between subheader and body** (`tools/dashboard_app.py:6804-6814`):

```python
if current_page == "Scanner Hub":
    st.subheader("Scanner Hub")
    st.caption("Pre-built pattern scanners — choose a scanner, select a universe, run.")
    help_panels.render("scanner_hub")          # line 6809
    __import__("scanner_plans").render()       # line 6810  <-- suspect
    # ── Scanner card grid … ── (line 6813, never reached)
```

Candidates for the killing exception:
1. `help_panels.render("scanner_hub")` → `PANELS["scanner_hub"]` → `help.beginner_mode_toggle(key="scanner_hub_beginner_mode")` — if `ui_help` (imported as `help`) raises or `beginner_mode_toggle` touches missing session state, the page dies here.
2. `__import__("scanner_plans").render()` — `scanner_plans.render(expanded: bool = False)` has a default, so this specific call is NOT the bug on its own, but if `scanner_plans` import itself fails or `render` body raises (e.g. `load()` → `json.loads` on a corrupt cache file), it dies here.

**Fix direction:** wrap lines 6809-6810 in try/except so a help-panel or census-render failure can't kill the whole Scanner Hub page; surface a small "help unavailable" note instead of a blank body.

## Performance (confirmed slow; suspected causes)

| Area | Code | Concern |
|------|------|---------|
| Home load | `tools/dashboard_app.py` top of file | ~4.5s before Scanner Hub even opens — breadth strip + verdict card + index strip all render on Home load |
| Universe load | `cached_fetch_bhavcopy_universe(bhav_top_n)` (:7007) | Whole-exchange bhavcopy + top-N; Top 500 default = ~500 symbols |
| Single scan | `sc.run_scanner(...)` + per-symbol `cached_fetch_ohlcv` (:7227-7229) | One OHLCV fetch per symbol; 500 symbols = slow; quality_peAD path also fetches fundamentals per symbol (:7221) |
| Pipeline | Batch `yf.download` 2y for all symbols then per-scanner (`:7117-7180`) | Good batching, but still downloads 2y for 500 names upfront; full-history scanners fall back to per-symbol cached fetch |
| Overall Rating | `_overall_rating(cached_fetch_ohlcv(...), ...)` per hit (:7238-7242) | One more fetch per hit after the scan |
| Cached results | `db.get_scanner_run_dates` / `get_scanner_run` (:7048-7064) | Reads exist; need to confirm they return data and render (S-1 says body never reaches this point) |

## Cached-result rendering (S-3, suspected)

`db.get_scanner_run_dates(selected_scanner)` (:7048) and `db.get_scanner_run(...)` (:7059) exist, plus `save_scanner_run` (:7178, :7249) and `get_saved_scanner_hits` (:7253). Because the page body dies before reaching `:7048`, cached results can never render. Fixing S-1/S-2 likely unblocks S-3; then verify cache load path shows results.

## Recommended remediation order

1. **Stop the bleed:** try/except around `help_panels.render("scanner_hub")` and `__import__("scanner_plans").render()` so Scanner Hub body always renders even if a help panel or the trade-plan census errors. Surface a graceful note instead of a blank page.
2. **Re-run live QA:** confirm body + "Run Scanner" + cached results render; confirm clicking ▶ Run / Load Market Universe doesn't terminate the Streamlit process.
3. **Performance pass:** profile Home load and Scanner Hub scan; batch/cache OHLCV where per-symbol fetches happen; consider lazy-loading breadth/verdict off Home's critical path.
4. **Cache render check:** with body fixed, run a scan, save to DB, refresh page, confirm "Cached results" expander loads prior run without re-fetching.
5. **Backlog hygiene:** add each confirmed bug + perf item to the repo backlog (this file) with owner/priority.

## Verification checklist (when Bash/Playwright permission is restored)

- [ ] Home › Screening › Scanner Hub: body renders ("Run Scanner", cards, universe, cached results)
- [ ] Click ▶ Run on a scanner: page stays alive, results or "No stocks matched" appears
- [ ] Click "Load Market Universe": universe loads without process termination
- [ ] Run a scan → save → refresh page → "Cached results" expander shows prior run, no re-fetch
- [ ] Console errors: 0 critical; network: no 4xx/5xx on Scanner Hub render
- [ ] Home load time improves after perf pass (baseline 4473 ms)

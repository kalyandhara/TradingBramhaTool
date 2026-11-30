# B-209 Pre-Open Gaps — final-review fixes (hand-over)

These are the leftovers from the whole-branch review of `docs/superpowers/plans/2026-11-29-pre-open-gap-reasons.md`. The reviewer's verdict was **"With fixes"**, with no Critical findings.

**Already fixed:**
- **Important 3:** same-day refiling no longer erases the in-window reason. `t1_reasons` now splits by the window before `material()` de-duplicates.
- **Store helpers added:** `preopen_store.last_run_for(trade_date)` and `has_clean_run(trade_date)`.

**Failing tests are ready in the patch.** Apply it first, then watch it fail:

```
git apply docs/superpowers/plans/2026-11-30-pre-open-review-fixes.patch
```

The patch adds these tests to `tools/test_preopen_job.py` and `tools/test_pre_open_gaps.py`:
- `test_prev_session_is_fetched_when_missing_from_store`
- `test_prev_session_skips_a_holiday`
- `test_window_ends_at_the_earliest_auction_stamp`
- `test_empty_filings_read_is_an_error`
- `test_degraded_recapture_keeps_a_clean_day`
- `test_run_error_for_the_day_is_readable`
- `test_run_error_note_only_when_the_day_had_an_error`

## Important — to fix, all in `tools/preopen_job.py::_capture` unless noted

1. **Previous session (line ~115).** Today `prev` is the newest *stored* bhav date. If the previous day's bhav was never stored (machine off, or the bhavcopy was late), the T1 window and the deals day slip back a whole session.
   - Fix: walk back weekdays from `td`, up to 7 days. Use a date if it is in `ps.bhav_dates()`. Otherwise call `deps.fetch_bhav(d)`; if a frame comes back, `save_bhav` it and use that date.
   - Do this in `capture_only` as well (↻ may fetch that one prior file). Update `test_capture_only_skips_bhav` so it only forbids fetching the *trade date*, and give it a 27-Nov bhav.
   - If no previous session is found → append the error "previous session unknown". If you do this, also give `test_degraded_recapture_keeps_a_clean_day`'s first run a 27-Nov bhav, so that run stays clean.
2. **Look-ahead (line ~128).** `auction_end = max(updated_at)` lets filings made between 09:08:15 and 09:08:30 count as reasons. Use `min(updated_at over on_day)`.
3. **Partial failures.**
   - (a) `filings == []` → append the error `"filings: empty read"`.
   - (b) Do every fetch BEFORE any write. Then, if anything failed and `ps.has_clean_run(td)` is true, skip `save_snapshot` and `save_reasons`. Set the error to include `"kept the clean capture of {td}"`, keep `trade_date` set so outcomes back-fill, and set `written = 0`.
   - (c) In `desk_pages/pre_open_gaps.py`, add a pure `run_error_note(run) -> str|None`, and have `render()` show it with `st.warning` for `ps.last_run_for(day)`.

## Minor — deferred

- A ca_flag row whose primary reason is T1/T1b/T2 loses its "not adjusted" / "raw → adjusted" note. Append the T0 tail to that row's text.
- The ⓘ ex-date list shows every dividend. List a row only when `factor` is set or the raw |gap| ≥ `MIN_GAP_PCT`.
- `fresh_dot` / `last_run` are not on the card.
- The ledger mixes timezones: `captured_at`, `run_at` and `computed_at` are Eastern, while `updated_at` is IST.
- An exception between `save_snapshot` and `save_reasons` leaves a day with no card and no runs row.
- The Home rerun costs ~300 ms for `load_card` + `to_avg`. Use `st.cache_data` keyed on (day, DB mtime).
- The job makes 5 NSE sessions per run; share one. Also, `_fill_history` re-fetches holiday dates.
- The subtitle hard-codes "2%" / "₹1 Cr". Import the constants instead.
- Unused parameters: `card_model(reasons=…)` and `run(now=…)`.
- A symbol missing from a published bhavcopy reads "after close" forever. Show "—" instead.
- The T1b `source_ref` lacks `deal_type`.
- Phone layout (375 px): the columns stack one cell per line.

## Pre-existing failures (not B-209)

- `test_retention::test_the_live_cache_and_dbs_are_fully_classified` fails on `trading_bramha.db:red_flag_eval` (B-191 has no rule for it).
- `test_desk_pages::test_no_page_imports_the_monolith` fails because 9 earlier extracted pages import `dashboard_app`.

## Also to check

- The first scheduled `preopen_daily` run (10:00 ET, which is 20:30 IST). Check Job History and the `runs` table to confirm the 09:08 snapshot is still served that late.

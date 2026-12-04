# Data retention policy

**Status:** approved 2026-11-29. Implemented by `tools/retention.py` (rules as
data, `RULES`) and `tools/backup.py`, scheduled as the `retention` and `backup`
jobs in `scheduler_core.py`. Tests: `test_retention.py`, `test_backup.py`.
Change a number here and in `retention.RULES` together.

    py -3 tools/retention.py            # dry run: what each rule would do
    py -3 tools/retention.py --apply    # act (the weekly job does this)
    py -3 tools/backup.py [--dry-run]

First live dry run (2026-11-29), 52 actions:
- gzip 42 scanner snapshots (41.8 MB);
- trim `pipeline.log` (26.6 MB to trash);
- clear 8 profile render caches (43.7 MB);
- remove 183 `fetch_log` rows.

Nothing was unclassified.

**Scope:** the file cache at `cache_paths.CACHE_ROOT`
(`%LOCALAPPDATA%\TradingBramha\cache`, ~720 MB, ~9,400 files), the SQLite DBs in
`tools/`, and the job logs. Not in scope: `tools/cache` (the pre-move copy you are
keeping; it is a manual decision when to remove it).

## What the inventory found (2026-11-29)

- **Space is not the problem.** C: has 494 GB free. Growth is roughly 50 MB a
  month (scanner snapshots ~20 MB, `scanner_run_cache` ~10 MB, `snapshots`
  ~13 MB, logs). The policy is about unbounded growth and backup.
- **Applied today, the proposed rules would delete almost nothing.** The oldest
  scanner snapshot is 85 days, the oldest job run is 98 days. The first run would
  clear only browser caches in the screener profile (~35 MB) and trim two
  oversized logs. The rules mostly matter from month 6 on.
- **The real gap is backup.** The cache left OneDrive on 2026-11-29, so frozen
  study inputs exist in one copy only. The DBs still sit in OneDrive, but
  OneDrive syncing a SQLite file *while a job writes it* can upload a torn copy.
- **Some retention already exists:**
  - `snapshot_store.prune(90)`: runs nightly from `snapshot_refresh`, and keeps
    the newest ok row per name.
  - `portfolio_db.prune_sector_map(keep=6)`.
  - `structured_logger`: rotates its JSON logs at 30 days.
  - `browser_cookie_helper`: trusts a saved screener session for 20 days.
  The policy keeps all of these as they are.
- **Unbounded today:**
  - `tools/pipeline.log`: 28.7 MB, a plain `FileHandler` in `screener_pipeline.py`.
  - The job logs in `tools/logs/`: `opportunity_daily.log` is 1.7 MB and `alert_watcher.log` 1.0 MB.
  - `scanner_daily_*.json`.
  - `job_runs`.
  - `alerts.jsonl` / `filings.jsonl`.

## The rule that decides most of it

**Anything the Recommendation Audit rebuilds from is a ledger, not a cache.**
`rec_audit_job` re-reads *all* of `daily_opportunities`, `hidden_treasures` and
`scanner_run_cache` each night to rebuild its episodes. Pruning any of them would
silently erase audit history. They are category (b) even though they look like
runtime output.

**Frozen study inputs are (b), not (a).** Bars fetched for a measured study
(e.g. `cardinality_deep`, `multibagger_bars`) cannot be re-fetched identically:
Yahoo re-adjusts history. Deleting them makes a recorded result irreproducible.

## Categories and proposed numbers

### (a) Re-fetchable market data: keep while used

| Item | Size | Rule |
|---|---|---|
| `ownership/`, `earnings/` (one file per symbol, overwritten on refresh) | 4.7 MB | delete a symbol file untouched for **365 days** (delisted / left the universe) |
| `concalls/` | 66 MB | delete a file untouched for **180 days** |
| `llm/` (hash-keyed model replies) | <1 MB | delete untouched for **180 days** |
| NSE lists, constituents, `last_close.json`, `industry_map.json`, universes, `bse/nse_equity_list.json` | ~2 MB | none: overwritten in place |
| `intraday.db` → `fetch_log` | 0.1 MB | keep **90 days** |
| `trading_bramha.db` → `health_checks` | — | keep **90 days** |

`participant_oi/` (2,610 daily CSVs back to 2016) and `nse_indices/` (dated
index closes) are re-fetchable in principle. But they are slow to rebuild, a
study depends on each (participant-OI study, B-184 sector bars), and they are
tiny (8 MB). **Moved to (b): keep forever.** Same for `intraday.db` → `bars` (back
to 2023) and `rec_audit.db` → `price_bars`.

### (b) Ledgers and study output: keep forever, back up

**Cache, study output:**
- `b19_verdicts/`: `claims_lint` ground truth.
- every `*_study.json` / `*_result.json` / `*_frames.pkl` in the cache root.
- `pmax_bands.json`, `score_calibration_rows.json`, `band_calibration.json`, `growth_calibration.json`.
- `event_study/`, `sbc_reading/`, `gex/`, `pcr/`, `yoga/`, `rule_runs/`, `bilateral_expansion/`.

**Cache, frozen study inputs:**
- `cardinality_deep/` 209 MB, `multibagger_bars/` 84 MB, `overlap/` 51 MB.
- `cardinality/` 45 MB, `backtest/` 32 MB, `svp_bars/` 29 MB.
- `ob_rules/`, `movers_edge/`, `pit_quality/`.

**Cache, small archives:** `participant_oi/`, `nse_indices/`.

**DB ledgers:**
- `daily_opportunities`, `daily_opportunity_cards`, `hidden_treasures`, `scanner_run_cache`.
- all of `rec_audit.db`.
- `equity_snapshots`, `sentiment_history`, `pcr_index_history`, `rs_rank_walk`, `universe_ratings`.
- `positions`, `watchlist*`, `symbol_notes`, `scanner_saved`, `settings`.
- `reversal_calendar.db`.
- `llm_reads.db` (the record of which model version read what).
- all of `preopen.db` (pre-open gap ledger: auction snapshots, reasons, outcomes, bhav turnover). NSE serves only the latest auction, so a missed day cannot be re-fetched (rule `b-preopen`, added 2026-11-30).
- `sector_dim` (SCD2 sector history — a closed row is the only record of a past classification) and `red_flag_eval` (B-191 flag lifecycle — `first_seen`, `duration_q` and `resolved` are computed from every past quarter's row) — rule `b-history-tables`, added 2026-12-03.

Total ≈ 600 MB of cache plus ~140 MB of DBs. The cache part is static: almost
nothing in it changed in the last 70 days.

### (c) Runtime history: keep N days

| Item | Today | Rule | Why this number |
|---|---|---|---|
| `scanner_daily_*.json` | 52 files, 55 MB | **gzip after 14 days, delete after 365 days** | The hits are also in `scanner_run_cache` (since 2026-08-14), so this is the second copy. Gzip cuts ~1 MB a day to ~0.1 MB. |
| `job_runs` | 4,279 rows, 98 days | keep **400 days** | The Job History page offers a 365-day window. |
| `snapshots` | 731 rows | unchanged: **90 days** + newest ok per name | already enforced by `snapshot_refresh` |
| `sector_map` | 2,261 rows | unchanged: newest **6 periods** | already enforced |
| `alerts/alerts.jsonl`, `alerts/filings.jsonl` | 115 + 124 KB | drop lines older than **365 days** | The digest reads only the last 24 h; a year keeps an alert-review trail. |
| `alerts/*_seen.json`, `alert_state.json` | small | **never trimmed** | They stop repeat emails; trimming them would re-send old alerts. |
| Job logs `tools/logs/*.log`, `tools/*.log` (incl. `pipeline.log`) | 4.6 MB + 29 MB | when a log passes **10 MB**, keep its newest **2 MB** | Run history lives in `job_runs`. The log is for reading the latest failures. |

### (d) Secrets and sessions: short TTL, never backed up

| Item | Rule |
|---|---|
| `pw_screener_profile/` browser caches (`Default/Cache`, `Default/Code Cache`, `GPUCache`, `GrShaderCache`, `ShaderCache`, `GraphiteDawnCache`, `Dawn*Cache`) ≈ 37 MB | clear **weekly**. Pure render cache; the login is untouched. |
| `pw_screener_profile/` as a whole (the logged-in screener.in session) | delete if unused for **60 days**. The next screener use then needs one "Connect" login. |
| `screener_session.json` (absent in the new cache today) | delete when `captured_at_epoch` is older than **30 days** |
| `settings.screener_sessionid` and `settings.digest_gmail_app_pw` in `trading_bramha.db` | Left in the live DB, which OneDrive syncs. The DB backup blanks both in its copy, using `secure_delete` + `VACUUM` so the old value is not left in free pages. Restoring from a backup means re-entering both. |

(d) items are **erased, not quarantined**: a 14-day copy of a secret would defeat the TTL.

## How deletion works (safety)

1. **Dry run is the default.** `py -3 tools/retention.py` only reports what each
   rule *would* do (files, rows, MB). Deleting needs `--apply`.
2. **Quarantine, not hard delete.** Applied deletes are recoverable for a while:
   - files move to `%LOCALAPPDATA%\TradingBramha\retention_trash\<date>\`, keeping their relative paths;
   - deleted DB rows are exported to JSONL there first;
   - trash older than **14 days** is purged.
3. **Rules are data.** Each rule names its category, path or table, and number
   in one table in `retention.py`. This page and that table must agree. A test
   checks that every cache folder and DB table is covered by a rule or an explicit
   keep-forever entry, so a new folder is a test failure until classified.
4. **Locked files are skipped, not forced.** A log held open by a running job is
   reported and retried next week.
5. **DB space:** after row deletes, `VACUUM` runs on that DB, and only when its
   free pages exceed 20 %.

## Backup proposal (categories b + DBs)

- **What:**
  - each DB, copied with SQLite's online backup API, so the copy is consistent even mid-write, then zipped;
  - plus an incremental mirror of the category-(b) cache paths: changed files only.
- **Where:** `OneDrive\Documents\Trading\TradingBramha-backup\` (`db\` and
  `cache\`). Override with `$TRADING_BACKUP_DIR`.
  This is outside the repo but synced by OneDrive, so it leaves the machine. The
  backup files are written once and never modified, which is safe for OneDrive.
- **How many:** 7 daily + 4 weekly + 6 monthly DB zips. The first zip
  (2026-11-29) was 48.8 MB, so the full set is ~850 MB. The cache mirror was
  581 MB (7,071 files) on its first run, then a few MB a month.
- **When:** the `backup` job, nightly after `rec_rescore` (17:45). `retention`
  runs weekly on Sunday, after that night's backup.
- **Excluded:** category (d), the scanner snapshots (category c), and `tools/cache`.

## Jobs

| Job | Schedule (local, US Eastern) | Command |
|---|---|---|
| `backup` | daily 18:15, every day | `backup.py` |
| `retention` | weekly, Sun 18:45 | `retention.py --apply` |

Each prints a `##RESULT` line into its log and into `job_runs`, like every
other job. Both are in the Scheduler Hub registry. Registering the Windows
tasks is done from the hub, as for every job.

# Pre-Open Gap Reasons (Phases 0–3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Pre-Open Gaps" card on Home → *What moved today*. It lists the day's NSE call-auction gappers, adjusted for corporate actions. Each gapper carries a reason graded by trust (T0 ex-date, T1 filed, T1b deal, T2 sector cluster) or an explicit "no reason on record". It also shows how the gap ended the day. Everything is captured daily into a ledger.

**Architecture:** Pure modules do the work, each tested on fixtures:
- `nse_corp_actions` handles ex-date adjustment.
- `preopen` parses the auction.
- `preopen_reasons` attaches reasons.
- `preopen_outcomes` handles the day outcome and the turnover average.

`preopen_store` owns `tools/preopen.db`. A CLI, `preopen_job`, runs daily at **10:00 local (US Eastern)**. That is 20:30 IST in winter and 19:30 IST in summer: after the close and after the bhavcopy is published, on the same weekday as the IST session. The job captures the auction, reasons over it, and back-fills outcomes. The card lives in `desk_pages/pre_open_gaps.py`, reads only the DB, and is mounted with one line in `dashboard_app.py`.

**Tech Stack:**
- Python 3.14 (`C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe`).
- requests, through `nse_shareholding_fetch._new_session()` and `.HEADERS`.
- pandas, sqlite3, zoneinfo.
- Streamlit 1.57.
- pytest.

**Spec:** `trading-wiki/wiki/analyses/Pre-Open-Gap-Reasons-Assessment.md` (§2, §3, §5, §6, §7 and §9 Phases 0–3). This plan **supersedes Tasks 1–3 of** `docs/superpowers/plans/2026-10-22-pre-open-analysis.md`. Its parsing and store designs are reused here, but its job times were written in IST and would run in Eastern time. The 2026-10-22 plan's 5-minute outcomes and setup score stay parked.

**Defaults taken for the assessment's open questions** (the user approved Phases 0–3 without answering them; each one is a named constant or out of scope, so it is cheap to change):
- **Q1 (live auction):** there is no live job. A ↻ button on the card can capture during the pre-open window. That capture is labelled INDICATIVE.
- **Q2 (filter):** EQ series, |adjusted gap| ≥ 2%, and auction value ≥ ₹1 Cr *or* in F&O. The card has an F&O-only toggle.
- **Q3–Q6 (ontology, "Likely" cues, LLM phrasing, backfill study):** these are Phases 4–6 and are not in this plan. Reason text is `volume_anomaly.filing_headline()`, verbatim.
- **Changes from the assessment.** Each one is recorded so that it is a decision, not a drift:
  - **Job at 10:00 local, not 07:00.** At 07:00 ET it is 16:30–17:30 IST, which is often before NSE publishes the bhavcopy, so the day outcome would always lag a day.
  - **MCap only where the F&O feed carries it.** Other rows show "—". There is no yfinance call per row.
  - **Copy as text only.** Copy-as-image is deferred.

## Global Constraints

- **`dashboard_app.py` gains at most +1 line and 0 new top-level statements.** `tools/test_monolith_ratchet.py` must pass as it is at execution time. Other sessions are lowering `MAX_LINES` through B-87r, so re-read the file before editing.
- **Network only through `nse_shareholding_fetch._new_session()` and `.HEADERS`.** Fetchers never raise; they return `(value, error_str)`.
- **Every threshold is a named module constant**, commented `# untested prior`.
- **A missing value stays `None`/NaN and renders "—".** It never renders as 0. "No reason on record" is a stored state (`tier="NONE"`), not a blank.
- **All dates are IST trade dates taken from the feed** (`lastUpdateTime`), never from `date.today()`. Use `ZoneInfo("Asia/Kolkata")` wherever "now" matters.
- **No inferred reason is worded as fact.** Badge copy is fixed:
  - `EX-DATE`
  - `FILED · <BUCKET>`
  - `DEAL`
  - `CLUSTER · <Sector>`
  - `NO REASON ON RECORD`
- **The card's footer is fixed copy:**
  > "Reasons are filings, corporate actions, deals or sector clusters on record — a reason on record is not proof of cause. No reason is model-generated. Attention list, not a signal."
- **Card style.** One bordered card, built with `st.container(border=True)` and native `st.columns` rows. Badges use Streamlit `:color-badge[...]` markdown, as in `desk_pages/llm_filings.py`. No `st.dataframe` for the card body, and no `<style>` in the same `st.markdown` call as visible markup.
- **Retention.** `tools/preopen.db` gets a category-(b) keep rule *in the same task that creates the DB*. `test_retention.py::test_the_live_cache_and_dbs_are_fully_classified` must pass.
- **Tests.** Run with `C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe -m pytest tools/<file> -q` from the repo root.
- **Browser checks** go on a fresh `:8502` (`dashboard-fresh` in `.claude/launch.json`).
- **Commits.** Commit only your own files. Never stash, reset or switch branches: other sessions share this checkout. Messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Ex-date rows, multi-action days.** A bonus and a split on the same symbol and date multiply their factors. A dividend or rights issue adjusts nothing but sets `ca_flag`, so the row shows `EX-DATE` with the raw gap and the note "not adjusted". → Task 1, `test_bonus_and_split_compose`, `test_dividend_flags_but_does_not_adjust`.
2. **Weekend and holiday gaps.** The previous session is the latest bhavcopy date *before* the auction date, not "yesterday". The T1 window for Monday 30-Nov starts Friday 27-Nov at 15:30 IST. → Task 4, `test_window_spans_weekend`.
3. **No look-ahead.** A filing time-stamped 09:08:17 when the auction's `lastUpdateTime` is 09:08:16 is not a reason. It goes to `later_today`. → Task 4, `test_filing_after_auction_is_not_a_reason`.
4. **Bhavcopy not yet published when the job runs.** Outcomes stay None. The next run back-fills every stored date that lacks them, up to `OUTCOME_BACKFILL_DAYS` days back. The card shows "after close", not 0. → Task 3, `test_missing_bhav_leaves_outcome_none`; Task 5, `test_job_backfills_missing_outcomes`.
5. **NSE blocked (403 or HTML).** The job saves nothing and exits 2. The card keeps showing the last stored session, labelled with its date. A ↻ error is shown as a callout. → Task 2, `test_fetch_returns_error_on_non_json`; Task 5, `test_job_exits_2_and_saves_nothing_on_fetch_error`.

---

## File Structure

| File | Responsibility |
|---|---|
| `tools/nse_corp_actions.py` (new) | Fetches ex-date corporate actions and turns a subject into a price factor. |
| `tools/preopen.py` (new) | `AuctionRow`, `parse_preopen`, `fetch_preopen`, `adjust`, `card_filter`. No DB, no Streamlit. |
| `tools/preopen_store.py` (new) | `tools/preopen.db`: snapshots, reasons, outcomes, the bhav turnover history, and the meta for each run. |
| `tools/preopen_outcomes.py` (new) | Pure day outcome from bhavcopy rows, plus the 20-session turnover average. |
| `tools/preopen_reasons.py` (new) | IST window, T0/T1/T1b/T2 reason rows, and primary-reason selection. Pure, given its inputs. |
| `tools/preopen_job.py` (new) | Daily CLI: capture → adjust → reasons → outcomes back-fill. `main(argv) -> int`. |
| `tools/desk_pages/pre_open_gaps.py` (new) | `card_model(...)` (pure), `card_text(...)` (pure), `render()`. |
| `tools/desk_pages/__init__.py` | Adds `home_preopen_gaps()`, a lazy wrapper. |
| `tools/dashboard_app.py` | +1 line under `st.markdown("#### 📈 What moved today")`. |
| `tools/screener_pipeline.py` | `fetch_bhavcopy_frame` also returns `open, high, low` (an additive change). |
| `tools/scheduler_core.py` | Adds `JobSpec` `preopen_daily`. |
| `tools/retention.py` + `trading-wiki/DATA_RETENTION_POLICY.md` | Rule `b-preopen`. |
| `tools/fixtures/preopen_all_sample.json`, `tools/fixtures/corp_actions_sample.json`, `tools/fixtures/filings_window_sample.json` (new) | Trimmed real payloads. |
| `tools/test_<module>.py` (new) | One test file per module. |

---

# Phase 0: Spikes and corporate actions

### Task 0: Three probes (no code kept)

Write the results into the assessment's **Outcome** section and into `trading-wiki/wiki/log.md`. Scripts go in the scratchpad, never in the repo.

- [ ] **Step 1: Snapshot persistence.** Call `market-data-pre-open?key=ALL` at about 07:00 Eastern on a trading day; that is about 17:30 IST. Record `lastUpdateTime`. It is expected to be that day's 09:08. If it is not, change `preopen_daily.default_time` in Task 5 to a time when it still is, and record why.
- [ ] **Step 2: Bulk and block deal history.** Probe `https://www.nseindia.com/api/historical/bulk-deals?from=DD-MM-YYYY&to=DD-MM-YYYY` (and `block-deals`) for the previous session. If it returns JSON rows with a date, T1b in Task 4 reads it through `fetch_deals_for(day)`. If it does not, set `T1B_ENABLED = False` in Task 4 and record why.
- [ ] **Step 3: Announcements depth.** Call `nse_filings_feed.fetch(days=7, today=date(2024, 1, 15))`. Record whether it returns rows. This is input for Phase 6 only; it changes nothing here.
- [ ] **Step 4: Commit** the wiki note: `docs(preopen): phase-0 probe results`.

### Task 1: Corporate-action factors

**Files:**
- Create: `tools/nse_corp_actions.py`, `tools/fixtures/corp_actions_sample.json`, `tools/test_nse_corp_actions.py`

**Interfaces:**
- Produces:
  - `CA_URL = "https://www.nseindia.com/api/corporates-corporateActions?index=equities&from_date={d}&to_date={d}"`. `d` is `DD-MM-YYYY`.
  - `fetch_ex_date(day: date, session=None) -> tuple[list[dict], str | None]`. Each dict holds the raw NSE fields `symbol, subject, exDate`.
  - `CorpAction` (frozen dataclass): `symbol: str, subjects: tuple[str, ...], factor: float | None, flag: bool`.
    - `factor` multiplies the **previous close**. It is None when nothing is adjustable.
    - `flag` is True for any action on the date.
  - `price_factor(subject: str) -> float | None`.
  - `actions_by_symbol(rows: list[dict]) -> dict[str, CorpAction]`.

- [ ] **Step 1: Save the fixture.** Fetch 30-Nov-2026 (`fetch_ex_date(date(2026,11,30))`) and keep the TECHM and INTERARCH rows. Add 3 hand-written rows:
  - `{"symbol":"DIVCO","subject":"Dividend - Rs 5 Per Share"}`
  - `{"symbol":"MULTI","subject":"Bonus 1:2"}`
  - `{"symbol":"MULTI","subject":"Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share"}`
- [ ] **Step 2: Write the failing tests:**

```python
def test_bonus_one_for_one_halves(): assert price_factor("Bonus 1:1") == pytest.approx(0.5)
def test_bonus_a_for_b(): assert price_factor("Bonus 1:2") == pytest.approx(2 / 3)
def test_split_ten_to_two(): assert price_factor(
    "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share") == pytest.approx(0.2)
def test_dividend_flags_but_does_not_adjust(sample):
    a = actions_by_symbol(sample)["DIVCO"]; assert a.factor is None and a.flag
def test_bonus_and_split_compose(sample):
    assert actions_by_symbol(sample)["MULTI"].factor == pytest.approx(2 / 3 * 0.5)
def test_techm_30nov_real_row(sample): assert actions_by_symbol(sample)["TECHM"].factor == pytest.approx(0.5)
def test_fetch_never_raises(): rows, err = fetch_ex_date(date(2026, 11, 30), session=_Boom()); assert rows == [] and err
```

- [ ] **Step 3: Run the tests and confirm they fail.** `python -m pytest tools/test_nse_corp_actions.py -q`. Expected: ImportError.
- [ ] **Step 4: Implement.**
  - `price_factor` handles bonus `a:b` (a new shares for every b held) as `b / (a + b)`.
  - It handles a split or sub-division `From Rs X ... To Rs Y` as `Y / X`.
  - It returns None for anything else: dividend, rights, AGM, interest and so on.
  - `actions_by_symbol` multiplies the non-None factors per symbol. `factor` stays None only when every subject returned None.
- [ ] **Step 5: Run the tests.** Expected: 7 passed.
- [ ] **Step 6: Commit:** `feat(preopen): NSE corporate-action ex-date price factors`

---

# Phase 1: Capture and store

### Task 2: Auction parse, adjust and card filter

**Files:**
- Create: `tools/preopen.py`, `tools/fixtures/preopen_all_sample.json`, `tools/test_preopen.py`

**Interfaces:**
- Consumes: `CorpAction` (Task 1).
- Produces:
  - `PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open?key={key}"`
  - `AuctionRow` (frozen dataclass). Fields:
    - `symbol: str, series: str, prev_close: float|None, iep: float|None, gap_pct: float|None`
    - `final_qty: int|None, auction_value: float|None` (₹, `final_qty × iep`)
    - `buy_qty: int|None, sell_qty: int|None, mcap: float|None` (₹; F&O key only; `"-"` becomes None)
    - `updated_at: datetime|None` (naive IST)
  - `parse_preopen(payload: dict|None) -> list[AuctionRow]`
  - `fetch_preopen(key: str = "ALL", session=None) -> tuple[list[AuctionRow], str|None]`
  - `AdjustedRow` (frozen dataclass): `row: AuctionRow, factor: float|None, adj_prev_close: float|None, adj_gap_pct: float|None, ca_subjects: tuple[str,...], ca_flag: bool, at_band: bool`
  - `adjust(rows: list[AuctionRow], actions: dict[str, CorpAction]) -> list[AdjustedRow]`
  - Constants (`# untested prior`):
    - `MIN_GAP_PCT = 2.0`
    - `MIN_AUCTION_VALUE_RS = 1e7`
    - `BAND_LEVELS = (5.0, 10.0, 20.0)`, `BAND_EPS = 0.05`
  - `card_filter(rows: list[AdjustedRow], fo: set[str], *, fo_only: bool = False) -> list[AdjustedRow]`. It keeps rows that are:
    - series `EQ`,
    - with `adj_gap_pct` not None and `|adj_gap_pct| ≥ MIN_GAP_PCT`,
    - and with `auction_value ≥ MIN_AUCTION_VALUE_RS` or `symbol in fo`.

- [ ] **Step 1: Save the fixture.** Fetch `key=ALL` once. Keep the top-level keys and 5 `data` items:
  - one gap-up EQ with value ≥ ₹1 Cr;
  - one gap-down EQ;
  - one with `IEP` 0;
  - one with `preOpenMarket` deleted;
  - one with series `BE`.
- [ ] **Step 2: Write the failing tests** (`UP_SYM` etc. are read from the fixture in a fixture helper):

```python
def test_gap_is_iep_over_prev_close(sample): r = _by(sample)[UP_SYM]; assert r.gap_pct == pytest.approx((r.iep / r.prev_close - 1) * 100)
def test_zero_iep_gives_no_gap(sample): assert _by(sample)[ZERO_SYM].gap_pct is None
def test_missing_preopen_block_keeps_symbol(sample): r = _by(sample)[BARE_SYM]; assert r.iep is None and r.prev_close is not None
def test_dash_mcap_is_none(sample): assert _by(sample)[UP_SYM].mcap is None
def test_updated_at_is_ist_naive(sample): assert _by(sample)[UP_SYM].updated_at.tzinfo is None
def test_fetch_returns_error_on_non_json(): rows, err = fetch_preopen("ALL", session=_Fake(text="<html>")); assert rows == [] and err
def test_adjust_bonus_turns_artefact_into_real_gap():
    r = _row("TECHM", prev=1600.0, iep=803.5); a = adjust([r], {"TECHM": CorpAction("TECHM", ("Bonus 1:1",), 0.5, True)})[0]
    assert a.adj_gap_pct == pytest.approx((803.5 / 800.0 - 1) * 100) and a.ca_flag
def test_adjust_flag_only_keeps_raw_gap():
    a = adjust([_row("DIVCO", prev=100, iep=97)], {"DIVCO": CorpAction("DIVCO", ("Dividend",), None, True)})[0]
    assert a.adj_gap_pct == pytest.approx(-3.0) and a.ca_flag
def test_at_band(): assert adjust([_row("B", prev=100, iep=105)], {})[0].at_band
def test_card_filter_value_or_fo():
    rows = adjust([_row("BIG", 100, 103, value=2e7), _row("THIN", 100, 103, value=1e5), _row("FOTHIN", 100, 103, value=1e5)], {})
    assert {a.row.symbol for a in card_filter(rows, fo={"FOTHIN"})} == {"BIG", "FOTHIN"}
def test_card_filter_excludes_be_series(sample): assert BE_SYM not in {a.row.symbol for a in card_filter(adjust(parse_preopen(sample), {}), set())}
```

- [ ] **Step 3: Run the tests and confirm they fail.**
- [ ] **Step 4: Implement.**
  - Prefer the `detail.preOpenMarket` fields; fall back to `metadata`.
  - Coerce numbers by stripping commas.
  - Parse `lastUpdateTime` with `"%d-%b-%Y %H:%M:%S"`.
  - `adj_prev_close = prev_close × factor` when `factor` is set; otherwise `prev_close`.
- [ ] **Step 5: Run the tests.** Expected: 11 passed.
- [ ] **Step 6: Commit:** `feat(preopen): parse NSE auction, adjust for corporate actions, card filter`

### Task 3: Store, retention rule, and day outcomes

**Files:**
- Create: `tools/preopen_store.py`, `tools/preopen_outcomes.py`, `tools/test_preopen_store.py`, `tools/test_preopen_outcomes.py`
- Modify:
  - `tools/screener_pipeline.py` (`fetch_bhavcopy_frame`: add `open, high, low` sniffed from `OPNPRIC|OPEN_PRICE`, `HGHPRIC|HIGH`, `LWPRIC|LOW`, NaN when absent);
  - `tools/retention.py` (`RULES`);
  - `trading-wiki/DATA_RETENTION_POLICY.md`.

**Interfaces:**
- Consumes: `AdjustedRow` (Task 2).
- Produces (`preopen_store`):
  - `DB_PATH = HERE / "preopen.db"`, `init_db(db_path=DB_PATH)`, `FINAL_AFTER = time(9, 8)`.
  - Tables, each with a primary key:
    - `auction_snapshots(trade_date, symbol, series, prev_close, iep, gap_pct, adj_prev_close, adj_gap_pct, factor, ca_subjects, ca_flag, at_band, final_qty, auction_value, buy_qty, sell_qty, mcap, fo, provisional, updated_at, captured_at, PK(trade_date, symbol))`
    - `gap_reasons(trade_date, symbol, tier, bucket, text, source_ref, url, derivation, confidence, is_primary, later_today, PK(trade_date, symbol, tier, source_ref))`
    - `gap_outcomes(trade_date, symbol, open, high, low, close, open_vs_iep_pct, close_vs_iep_pct, gap_filled, held, computed_at, PK(trade_date, symbol))`
    - `bhav_turnover(trade_date, symbol, turnover, PK(trade_date, symbol))`
    - `runs(trade_date, run_at, n_rows, n_card, error, PK(trade_date, run_at))`
  - `save_snapshot(rows: list[AdjustedRow], fo: set[str], *, captured_at: datetime, db_path=DB_PATH) -> tuple[str|None, int]`. Returns `(trade_date, written)`. `trade_date` is the most common `updated_at.date()`.
  - `save_reasons(trade_date: str, reasons: list["ReasonRow"], db_path=DB_PATH) -> int`. This replaces that date's rows.
  - `save_outcomes(trade_date: str, outcomes: list["Outcome"], db_path=DB_PATH) -> int`
  - `load_card(trade_date: str, db_path=DB_PATH) -> pd.DataFrame`. This is the snapshot LEFT JOIN the primary reason LEFT JOIN the outcomes, plus a `to_avg` column (₹). `to_avg` is `preopen_outcomes.turnover_avg` over the stored `bhav_turnover` sessions before `trade_date`. Columns not yet filled are NaN.
  - `load_reasons(trade_date: str, db_path=DB_PATH) -> pd.DataFrame`
  - `trade_dates(db_path=DB_PATH) -> list[str]`, newest first.
  - `dates_missing_outcomes(db_path=DB_PATH, days: int = 10) -> list[str]`
  - `log_run(...)` and `last_run(db_path=DB_PATH) -> dict|None`.
- Produces (`preopen_outcomes`):
  - `Outcome` (frozen dataclass), with the `gap_outcomes` fields except `trade_date` and `computed_at`.
  - `compute_outcome(symbol: str, iep: float|None, adj_prev_close: float|None, adj_gap_pct: float|None, bhav_row: dict|None) -> Outcome`. Definitions, with `d = sign(adj_gap_pct)`:
    - `gap_filled` is `low ≤ adj_prev_close` when d > 0, and `high ≥ adj_prev_close` when d < 0.
    - `held = d × (close − adj_prev_close) > 0`.
    - The percentages are measured against `iep`.
    - With `bhav_row` None, every field except `symbol` is None.
  - `turnover_avg(history: pd.DataFrame, symbols: list[str], sessions: int = 20) -> dict[str, float|None]`, in ₹. A symbol with fewer than `MIN_SESSIONS = 10` sessions gets None.

- [ ] **Step 1: Write the failing tests:**
  - Store (`tmp_path` DB):
    - `test_trade_date_comes_from_feed_not_clock`
    - `test_final_snapshot_not_overwritten_by_provisional`
    - `test_rerun_replaces_not_duplicates`
    - `test_load_card_left_joins_reason_and_outcome`: 2 rows, 1 reason, 0 outcomes. Expect 2 rows, NaN outcome, and the primary-reason text present.
    - `test_dates_missing_outcomes`
    - `test_save_reasons_replaces_the_day`
  - Outcomes:
    - `test_gap_up_held_not_filled`
    - `test_gap_up_filled_when_low_hits_adj_prev`
    - `test_gap_down_held_sign`
    - `test_missing_bhav_leaves_outcome_none`
    - `test_turnover_avg_needs_min_sessions`
    - `test_turnover_avg_is_mean_of_last_n`
  - Bhavcopy: `tools/test_screener_pipeline_bhav.py::test_frame_has_ohl_columns`, using a hand-made CSV frame through the column sniffer. If `_fetch_bhav_df` cannot be fed directly, factor the sniffing into `_normalise_bhav(df) -> pd.DataFrame|None` and test that.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.** Use the 2026-10-22 plan's upsert: `ON CONFLICT … DO UPDATE … WHERE excluded.provisional <= auction_snapshots.provisional`.
- [ ] **Step 4: Add the retention rule.**

```python
Rule("b-preopen", "b", "keep", ("db:preopen.db:*",),
     note="NSE serves only the latest auction; a missed day is unrecoverable"),
```

  Add one matching line to the (b) table in `trading-wiki/DATA_RETENTION_POLICY.md`.
- [ ] **Step 5: Run the tests:**

```
python -m pytest tools/test_preopen_store.py tools/test_preopen_outcomes.py tools/test_screener_pipeline_bhav.py tools/test_retention.py -q
```

  Expected: all pass. That includes `test_the_live_cache_and_dbs_are_fully_classified` after `init_db()` has created the real `tools/preopen.db`. Run `python -c "import sys; sys.path.insert(0,'tools'); import preopen_store as s; s.init_db()"` first.
- [ ] **Step 6: Commit:** `feat(preopen): preopen.db ledger, day outcomes from bhavcopy, retention rule`

---

# Phase 2: Reasons

### Task 4: Reason tiers T0, T1, T1b, T2

**Files:**
- Create: `tools/preopen_reasons.py`, `tools/fixtures/filings_window_sample.json`, `tools/test_preopen_reasons.py`

**Interfaces:**
- Consumes:
  - `AdjustedRow` (Task 2).
  - `nse_filings_feed.material(rows)` (existing; adds `bucket`, `headline`, `amount`).
  - `filings_watch.filing_key(r)` (existing; `"symbol|when|category"`).
  - `sectors.lookup(symbols) -> {SYMBOL: sector|None}` (existing).
- Produces:
  - `IST = ZoneInfo("Asia/Kolkata")`, `CLOSE = time(15, 30)`
  - `T1B_ENABLED: bool`, set from the Task 0 Step 2 result.
  - Constants (`# untested prior`):
    - `CLUSTER_MIN_GAP_PCT = 1.0`
    - `CLUSTER_MIN_N = 3`
    - `CLUSTER_MIN_SHARE = 0.25`
  - `TIER_ORDER = ("T0", "T1", "T1b", "T2", "NONE")`
  - `ReasonRow` (frozen dataclass): `symbol, tier, bucket: str|None, text: str, source_ref: str, url: str|None, derivation: str, confidence: str` (`certain|high|medium`), `later_today: bool = False`, `is_primary: bool = False`
  - `reason_window(trade_date: date, prev_session: date, auction_end: datetime) -> tuple[datetime, datetime]`. Returns `(datetime.combine(prev_session, CLOSE), auction_end)`. Both are naive IST.
  - `t0_reasons(rows: list[AdjustedRow]) -> list[ReasonRow]`. For each row with `ca_flag`, the text is `"Ex-date: <subjects> — raw <g>% → adjusted <a>%"`, or `"… — not adjusted"` when `factor` is None.
  - `t1_reasons(rows, filings: list[dict], window: tuple[datetime, datetime]) -> list[ReasonRow]`. Each normalised filing's `when` is parsed with `"%d-%b-%Y %H:%M:%S"`.
    - A filing inside the window becomes a reason with `text = headline`, `bucket`, `url = pdf`, `source_ref = filing_key`.
    - A filing after the window's end, on the same IST date, becomes a reason with `later_today=True`.
  - `fetch_deals_for(day: date, session=None) -> tuple[list[dict], str|None]`. This exists only when `T1B_ENABLED`.
  - `t1b_reasons(rows, deals: list[dict]) -> list[ReasonRow]`. The text is `"Bulk/Block deal <prev session>: <client> <side> <qty>"`, one row per deal.
  - `t2_reasons(all_rows: list[AdjustedRow], card_rows: list[AdjustedRow], sector_of: dict[str, str|None]) -> list[ReasonRow]`.
    - For each canonical sector: `n_same` counts the EQ rows whose `|adj_gap| ≥ CLUSTER_MIN_GAP_PCT` in the card row's direction. `n_sector` counts the sector's EQ rows that have an IEP.
    - A cluster needs `n_same ≥ CLUSTER_MIN_N` and `n_same / n_sector ≥ CLUSTER_MIN_SHARE`.
    - The text is `"Sector cluster: <Sector> <n_same>/<n_sector> <up|down>"` and `source_ref = f"cluster:{date}:{sector}:{dir}"`.
    - A sector of None never clusters.
  - `pick_primary(reasons: list[ReasonRow], card_symbols: list[str]) -> list[ReasonRow]`.
    - Each card symbol gets exactly one `is_primary=True` reason: the first by `TIER_ORDER` among the reasons that are not `later_today`.
    - A symbol with no reason gets a synthesised `ReasonRow(symbol, "NONE", None, "No reason on record", f"none:{symbol}", None, "rule:none", "medium", is_primary=True)`.
    - T0 is primary only when it is the only reason, because the move itself still needs a reason. Its badge always shows anyway (Task 6).

- [ ] **Step 1: Save the fixture.** Take filings for 27–30-Nov from `nse_filings_feed.fetch(days=4, today=date(2026,11,30))`, or, if that window has aged out, any 4-day window that includes a weekend. Keep about 15 rows: KEC and E2E order wins, one APLAPOLLO M&A, noise rows, and one row time-stamped after 09:08 on the auction date. Edit that last row's `when` by hand if needed, and note the edit in the fixture's `_comment` key.
- [ ] **Step 2: Write the failing tests:**

```python
def test_window_spans_weekend():
    s, e = reason_window(date(2026,11,30), date(2026,11,27), datetime(2026,11,30,9,8,16))
    assert s == datetime(2026,11,27,15,30) and e == datetime(2026,11,30,9,8,16)
def test_filed_order_win_is_t1(filings, kec_row):
    r = t1_reasons([kec_row], filings, WIN); assert r[0].tier == "T1" and r[0].bucket == "ORDER_WIN" and not r[0].later_today
def test_filing_after_auction_is_not_a_reason(filings, late_row):
    r = t1_reasons([late_row], filings, WIN); assert r and all(x.later_today for x in r)
def test_noise_filing_gives_no_reason(filings, noise_row): assert t1_reasons([noise_row], filings, WIN) == []
def test_t0_text_shows_raw_and_adjusted(): assert "raw −49.8%" in t0_reasons([_techm_adj()])[0].text
def test_cluster_needs_n_and_share():
    rows = [_adj(f"M{i}", 2.5) for i in range(3)] + [_adj(f"F{i}", 0.1) for i in range(20)]
    sec = {**{f"M{i}": "Metals & Mining" for i in range(3)}, **{f"F{i}": "Metals & Mining" for i in range(20)}}
    assert t2_reasons(rows, rows[:1], sec) == []                       # 3/23 < 0.25
def test_cluster_fires_on_sector_wide_move():
    rows = [_adj(f"M{i}", 2.5) for i in range(4)] + [_adj("X", 0.1)]
    sec = {**{f"M{i}": "Metals & Mining" for i in range(4)}, "X": "Metals & Mining"}
    r = t2_reasons(rows, rows[:1], sec); assert r[0].tier == "T2" and "4/5 up" in r[0].text
def test_unmapped_sector_never_clusters(): assert t2_reasons([_adj(f"U{i}", 3) for i in range(5)], [_adj("U0", 3)], {}) == []
def test_primary_prefers_t1_over_t2_and_none_is_explicit():
    p = pick_primary([_r("A", "T2"), _r("A", "T1")], ["A", "B"]); prim = {x.symbol: x.tier for x in p if x.is_primary}
    assert prim == {"A": "T1", "B": "NONE"}
def test_t0_alone_is_primary(): assert [x.tier for x in pick_primary([_r("T", "T0")], ["T"]) if x.is_primary] == ["T0"]
```

- [ ] **Step 3: Run them and confirm they fail.**
- [ ] **Step 4: Implement exactly the definitions above.** Matching is by symbol, upper-cased and stripped. Reuse `nse_filings_feed.material` for bucketing and noise; do not duplicate its regexes.
- [ ] **Step 5: Run the tests.** Expected: 10 passed.
- [ ] **Step 6: Commit:** `feat(preopen): reason tiers T0/T1/T1b/T2 with strict IST window`

### Task 5: The daily job and its scheduler entry

**Files:**
- Create: `tools/preopen_job.py`, `tools/test_preopen_job.py`
- Modify: `tools/scheduler_core.py` (`JOBS`)

**Interfaces:**
- Consumes: Tasks 1–4, `screener_pipeline.fetch_bhavcopy_frame(date)`, `nse_filings_feed.fetch(days, session, today)`, `sectors.lookup`.
- Produces:
  - `OUTCOME_BACKFILL_DAYS = 10`
  - `run(*, now: datetime|None = None, deps: Deps|None = None, db_path=DB_PATH) -> dict`. Returns `{trade_date, written, n_card, reasons: {tier: n}, outcomes_filled: [dates], error}`.
  - `Deps` (dataclass of callables), so tests can inject fakes. Fields:
    - `fetch_preopen(key)`
    - `fetch_ex_date(day)`
    - `fetch_filings(days, today)`
    - `fetch_deals_for(day)`
    - `fetch_bhav(day)`
    - `sector_lookup(symbols)`
  - `capture_only(*, deps=None, db_path=DB_PATH) -> dict`, used by the card's ↻. It runs capture, adjust and reasons, with no bhav back-fill.
  - `main(argv) -> int`. It prints one JSON line and exits 0 when `written > 0` or outcomes were filled, and 2 on a fetch error. `--dry-run` prints without saving.
- Order of work inside `run`:
  1. `fetch_preopen("ALL")` and `("FO")`. FO only supplies the F&O set and `mcap`; an FO failure is noted, not fatal. An ALL failure means: save nothing, log the run, return the error.
  2. Take the trade date from the rows.
  3. Run `fetch_ex_date(trade_date)`, then `adjust`, then `save_snapshot`.
  4. The previous session is the newest `bhav_turnover` date before the trade date. If there is none, fetch the bhavcopy for up to 5 calendar days back.
  5. Run the T1 filings with `days=(trade_date − prev).days + 1`, `today=trade_date`.
  6. Run T1b if enabled, then T2 over all rows, then `pick_primary` over the `card_filter` rows, then `save_reasons`.
  7. Make sure `bhav_turnover` holds the 20 most recent sessions up to `prev`, fetching only the missing dates.
  8. For each date in `dates_missing_outcomes(days=OUTCOME_BACKFILL_DAYS)`, fetch that date's bhavcopy. If it exists, `compute_outcome` for the date's card rows and `save_outcomes`.
  9. `log_run`.

- [ ] **Step 1: Write the failing tests**, with fake `Deps` built from the Task 2/4 fixtures and a `tmp_path` DB:
  - `test_job_exits_2_and_saves_nothing_on_fetch_error`: ALL returns `([], "403")`. Expect `trade_dates == []` and `main` returning 2.
  - `test_fo_failure_still_saves_all`
  - `test_trade_date_and_window_use_feed_date`: `now` is a local Sunday 23:00. The feed says Monday. Filings are fetched with `today == Monday`.
  - `test_every_card_row_has_exactly_one_primary_reason`
  - `test_job_backfills_missing_outcomes`: the first run's fake bhav returns None for the trade date; the second run returns rows. Expect outcomes filled and the date listed in `outcomes_filled`.
  - `test_capture_only_skips_bhav`: the fake `fetch_bhav` raises if called.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Add the job:**

```python
"preopen_daily": JobSpec(id="preopen_daily", label="Pre-Open Gaps (capture + reasons)",
    desc="Saves NSE's 09:00–09:08 auction into preopen.db, adjusts ex-date gaps, attaches "
         "filed / deal / sector-cluster reasons, and back-fills day outcomes from the bhavcopy. "
         "NSE serves only the latest auction — a missed day is lost. ~1 min.",
    task_name="TradingBramha-PreopenDaily", kind="daily",
    command=f'"{PYTHON_EXE}" -X utf8 "{HERE / "preopen_job.py"}"',
    # 10:00 local (US Eastern) = 20:30 IST winter / 19:30 IST summer: after the close and
    # the bhavcopy, same weekday as the IST session; the auction snapshot is still served.
    default_time="10:00"),
```

- [ ] **Step 5: Run the tests, then do one live run:** `python -X utf8 tools/preopen_job.py`. Expected:
  - JSON with `written` ≈ 2,300, `n_card` between 5 and 60, and `error` null.
  - The `reasons` counts include `NONE`.
  - Record the line in the commit body.
- [ ] **Step 6: Commit:** `feat(preopen): daily capture+reasons+outcomes job and scheduler entry`

---

# Phase 3: The card on Home

### Task 6: Pre-Open Gaps card

**Files:**
- Create: `tools/desk_pages/pre_open_gaps.py`, `tools/test_pre_open_gaps.py`
- Modify:
  - `tools/desk_pages/__init__.py`: `def home_preopen_gaps() -> None`, a lazy import of `pre_open_gaps` followed by `.render()`, like `home_scanner_thumb`.
  - `tools/dashboard_app.py`: one line, `dpages.home_preopen_gaps()`, directly after `st.markdown("#### 📈 What moved today")`. It sits outside the lazy Load gate, because it only reads the DB.

**Interfaces:**
- Consumes: `preopen_store.load_card/load_reasons/trade_dates/last_run`, `preopen_job.capture_only`, `live_chrome.fresh_dot`.
- Produces:
  - `header_state(trade_date: str, updated_at: datetime|None, now_ist: datetime) -> tuple[str, str]`. It returns one of:
    - `("INDICATIVE", "Indicative · auction not settled · HH:MM:SS IST")` when `updated_at.time() < 09:08`;
    - `("FINAL", "Auction final · HH:MM:SS IST")` when the trade date is today's IST date;
    - `("SESSION_OF", "Session of DD-Mon")` otherwise.
  - `BADGE = {"T0": ":orange-badge[EX-DATE]", "T1": ":green-badge[FILED · {bucket}]", "T1b": ":blue-badge[DEAL]", "T2": ":violet-badge[CLUSTER · {sector}]", "NONE": ":gray-badge[NO REASON ON RECORD]"}`
  - `CardModel` (dataclass): `title, subtitle, state, up: list[dict], down: list[dict], ex_date: list[dict], footer_counts: str`. Each row dict holds `symbol, badge, text, url, gap, auction_cr, to_avg_cr, mcap_cr, day` (the day cell is `"held"/"faded"/"filled"/"after close"`).
  - `card_model(card: pd.DataFrame, reasons: pd.DataFrame, *, fo_only: bool, now_ist: datetime) -> CardModel`. Rules:
    - Up and down rows are sorted by `|adj_gap|` descending.
    - Ex-date rows that fail `card_filter` once adjusted are listed in `ex_date` only.
    - `footer_counts` reads `"N gaps · n filed · n deal · n cluster · n no reason on record"`.
  - `card_text(m: CardModel) -> str`. Plain text for copying: the header, then one line per row (`SYMBOL  +5.1%  FILED·ORDER_WIN  text`), then the footer copy.
  - `render() -> None`. Its layout:
    - one `st.container(border=True)`;
    - a top row with the title, a `st.selectbox` of trade dates (newest first), an F&O-only `st.toggle`, a ↻ `st.button` that calls `capture_only()` then `st.rerun()` and shows a callout on error, and a `st.popover("Copy")` holding `st.code(card_text(m))`;
    - a caption with `fresh_dot(...)` and the state text (accent for INDICATIVE);
    - "▲ Gapping up (n)" and "▼ Gapping down (n)" groups, each row `st.columns([1.3, 4.5, 0.9, 0.9, 0.9, 0.9])` with the PA deep link on the symbol (`?nav=predict&symbol=` + `urllib.parse.quote`);
    - an ⓘ ex-date list, then `footer_counts` and the fixed footer copy.
  - With no stored date at all, show `st.info` with: "No auction saved yet — enable **Pre-Open Gaps** in Scheduler Hub (runs 10:00 local), or press ↻ after 09:08 IST."

- [ ] **Step 1: Write the failing tests** (pure functions only, using hand-built DataFrames):

```python
def test_header_indicative_before_0908(): assert header_state("2026-11-30", datetime(2026,11,30,9,5,41), NOW)[0] == "INDICATIVE"
def test_header_session_of_on_later_day(): assert header_state("2026-11-27", datetime(2026,11,27,9,8,16), NOW)[1] == "Session of 27-Nov"
def test_rows_sorted_by_abs_gap_and_split_up_down(): m = card_model(CARD, REASONS, fo_only=False, now_ist=NOW); assert [r["symbol"] for r in m.up] == ["ZETWERK", "KEC"]
def test_none_reason_shows_explicit_badge(): assert "NO REASON ON RECORD" in _row(m, "ZETWERK")["badge"]
def test_missing_outcome_reads_after_close_not_zero(): assert _row(m, "KEC")["day"] == "after close"
def test_ex_date_artefact_listed_not_ranked(): assert "TECHM" in [r["symbol"] for r in m.ex_date] and "TECHM" not in [r["symbol"] for r in m.down]
def test_footer_counts(): assert m.footer_counts == "3 gaps · 1 filed · 0 deal · 0 cluster · 2 no reason on record"
def test_card_text_carries_footer_copy(): assert "No reason is model-generated" in card_text(m)
def test_fo_only_filters(): assert {r["symbol"] for r in card_model(CARD, REASONS, fo_only=True, now_ist=NOW).up} == {"KEC"}
def test_mounted_once_in_dashboard_app():  # ast/text read, like test_monolith_ratchet; do not import the app
    assert APP_TEXT.count("dpages.home_preopen_gaps()") == 1
```

- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the model, the text and `render()`, plus the two one-line wirings.
- [ ] **Step 4: Run the tests and the ratchet:**

```
python -m pytest tools/test_pre_open_gaps.py tools/test_monolith_ratchet.py -q
```

  Expected: all pass. If `MAX_LINES` has no headroom at execution time, do not raise it; tell the user.
- [ ] **Step 5: Browser check on a fresh :8502**, after the Task 5 live run. Open Home → What moved today and check that:
  - the card sits above the Load gate;
  - the up and down groups and the badges are visible, and at least one row shows NO REASON ON RECORD;
  - if the stored day had an ex-date, its ⓘ line is there;
  - switching to an older trade date shows "Session of …";
  - the F&O toggle shrinks the list;
  - Copy shows the text with its footer;
  - at 375 px there is no horizontal scroll;
  - the console has no errors.

  Take a screenshot.
- [ ] **Step 6: Commit:** `feat(preopen): Pre-Open Gaps card on Home (reason tiers, outcomes, ex-date notes)`

### Task 7: Wiki close-out

- [ ] **Step 1:** Update the assessment's **Outcome** section with what was built. Add the first live run's line and its tier counts, and note that T3–T5, the impact graph and the study are still pending.
- [ ] **Step 2:** Add a `trading-wiki/wiki/log.md` entry (`build | B-xxx Pre-Open Gaps card, phases 0–3`) and a row in `Open-Backlog.md`. Run `python tools/claims_lint.py` and expect it to be clean.
- [ ] **Step 3: Commit:** `docs(preopen): phases 0–3 built — wiki + backlog`

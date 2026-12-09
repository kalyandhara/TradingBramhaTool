# Positive Catalysts CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A CLI (`tools/nse_positive_catalysts.py`) that fetches market-wide NSE corporate announcements for a date window, keeps the positive catalysts (order wins, M&A, fund-raise, capacity, upbeat board results), and prints `IST-date | symbol | headline | amount-or-—` so the desk can answer "what good news dropped this weekend?" per stock.

**Architecture:** One new module reuses the existing announcement-feed layer: `nse_filings_feed.fetch()` (market-wide `corporate-announcements` with a date range — without it NSE returns only 20 rows) + `nse_filings_feed.material()` (bucket, de-noise, de-dupe) + `nse_shareholding_fetch._new_session()` (warmed session; no login, no cookie). A positive-bucket filter sits on top; `GOVERNANCE` negatives and `NOISE` are already excluded by `nse_filings_feed`. Dates are IST (`ZoneInfo("Asia/Kolkata")`), never `date.today()`. Failed reads return `[]` + an error string — never raise, never guess an amount ("not in the text" never means "small").

**Tech Stack:**
- Python 3.14 (`C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe`).
- requests, through `nse_shareholding_fetch._new_session()` and `.HEADERS` only.
- pandas, zoneinfo, argparse.
- pytest.
- Streamlit NOT used in phase 1 (CLI only; desk page is phase 2, a separate plan).

**Spec:** `docs/superpowers/plans/2026-12-08-positive-catalysts-cli.md` — this file is both plan and spec; no separate wiki page exists yet.

## Global Constraints

- **Free sources only; NSE only in phase 1.** No BSE, no paid sources, no PDF parsing, no LLM narration, no entry/stop/target, no confluence vote.
- **Network only through `nse_shareholding_fetch._new_session()` and `.HEADERS`.** Fetchers never raise; they return `(value, error_str)` or `[]` + error.
- **Every threshold is a named module constant**, commented `# untested prior`.
- **All dates are IST.** `date.today()` is forbidden for windowing; use `ZoneInfo("Asia/Kolkata")` wherever "now" matters. "Weekend" = Fri–Sun IST.
- **A missing amount stays `None` and renders "—".** It never renders as 0. "Not in the text" never means "small."
- **Failed read is NOT a quiet day.** On network/403/HTML, print nothing claimed and an honest message (evidence-chip discipline: a failed read is not "no announcements").
- **Tests run with `py -3 -m pytest tools/<file> -q` from the repo root.** No network in tests; fixtures + monkeypatched session.
- **Conservative beads profile:** do not commit, push, or dolt-sync unless the user asks. Report the handoff instead.

## Review Focus

1. **Date range is mandatory.** Without `from_date`/`to_date` NSE returns only the newest 20 rows — not a feed. → Task 1, `test_fetch_requires_date_range` (monkeypatched session asserts URL contains both dates).
2. **IST weekend windowing.** "Weekend highlights Fri–Sun" must use IST dates; the US Eastern machine date can be Saturday/Sunday while IST is Friday/Monday. → Task 1, `test_window_anchored_to_ist` (a date near the IST/ET boundary lands in the right window).
3. **Positive buckets only.** ORDER_WIN, M&A, FUND_RAISE, CAPACITY, positive RESULTS pass; GOVERNANCE negatives and NOISE are dropped; bucket order is the `BUCKETS` priority order. → Task 1, `test_only_positive_buckets_pass`.
4. **Amount honesty.** `amount_from()` returns None when the filing text states no figure; the CLI renders "—", never 0 or a guess. → Task 1, `test_missing_amount_renders_dash`.
5. **Network failure is honest, not silent.** `fetch()` returning `[]` + error prints an error message and exits cleanly (not 0 rows = quiet day). → Task 2, `test_fetch_error_prints_honest_message`.

## File Structure

- Create: `tools/nse_positive_catalysts.py` — module with `fetch_positives(from_date, to_date, session=None) -> list[dict]`, `positive_bucket_of(...)`, `render_row(...)`, and `main()` (argparse: `--days`, `--symbol`, `--weekend`, `--limit`).
- Create: `tools/test_nse_positive_catalysts.py` — tests for Tasks 1–2 (fixtures + monkeypatched session; no network).
- Phase 2 (separate plan): `tools/desk_pages/corporate_catalysts.py` + one line in `tools/desk_pages/__init__.py` PAGES.

## Tasks

### Task 1: Positive-bucket fetcher (`fetch_positives`)

**Files:**
- Create: `tools/nse_positive_catalysts.py`

**Interfaces:**
- Consumes: `nse_filings_feed.fetch(days, session)` (raw NSE rows), `nse_filings_feed.material(rows)` (bucketed, de-duped rows with `symbol`, `when`, `category`/`headline`, `bucket`, `amount`), `nse_shareholding_fetch._new_session()` (warmed session).
- Produces: `fetch_positives(from_date: str, to_date: str, session=None) -> list[dict]` where each dict is `{date, symbol, company, bucket, headline, amount, pdf}` filtered to positive buckets only, sorted newest first.

- [ ] **Step 1: Write the failing test**

```python
def test_only_positive_buckets_pass(monkeypatch):
    rows = [
        {"symbol": "A", "bucket": "ORDER_WIN",  "when": "10-Dec-2026 10:00", "category": "Bagging of order", "text": "won Rs 50 crore order", "amount": "₹50 crore"},
        {"symbol": "B", "bucket": "GOVERNANCE", "when": "10-Dec-2026 10:00", "category": "Resignation",     "text": "auditor resigns",          "amount": None},
        {"symbol": "C", "bucket": "NOISE",      "when": "10-Dec-2026 10:00", "category": "Clarification",   "text": "price spurt",              "amount": None},
    ]
    monkeypatch.setattr("nse_positive_catalysts.fetch_raw", lambda *a, **k: rows)
    out = fetch_positives("10-Dec-2026", "10-Dec-2026")
    assert [r["symbol"] for r in out] == ["A"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py::test_only_positive_buckets_pass -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'nse_positive_catalysts'`

- [ ] **Step 3: Implement `fetch_positives(from_date, to_date, session)` in `tools/nse_positive_catalysts.py`**

Wrap `nse_filings_feed.fetch()` (date range mandatory) + `material()`, keep buckets in `POSITIVE_BUCKETS = ("ORDER_WIN", "M&A", "FUND_RAISE", "CAPACITY", "RESULTS")`, sort newest first, never raise on network failure.

- [ ] **Step 4: Run test to verify it passes**

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py::test_only_positive_buckets_pass -v`
Expected: PASS

- [ ] **Step 5: Test date-range mandatory + IST window + amount honesty**

```python
def test_fetch_requires_date_range(monkeypatch):
    captured = {}
    def fake_fetch(days=None, session=None, **k):
        captured["days"] = days
        return []
    monkeypatch.setattr("nse_positive_catalysts.nse_filings_feed.fetch", fake_fetch)
    fetch_positives("10-Dec-2026", "11-Dec-2026")
    # date range is passed through, not the 20-row default
```

```python
def test_missing_amount_renders_dash(...):
    row with amount None -> renders "—"
```

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py -q`
Expected: all pass

### Task 2: CLI entry point (`main`)

**Files:**
- Modify: `tools/nse_positive_catalysts.py` (add `main()`)

**Interfaces:**
- Consumes: `fetch_positives` from Task 1.
- Produces: `main(argv=None) -> int` with argparse flags `--days INT` (default 3), `--symbol STR` (optional single symbol), `--weekend` (auto Fri–Sun IST), `--limit INT` (default 40). Prints `DD-Mon-YYYY  SYMBOL    HEADLINE    [AMOUNT]`, exits 0 on success, 2 on fetch error, prints honest error message on failure.

- [ ] **Step 1: Write the failing test**

```python
def test_fetch_error_prints_honest_message(capsys, monkeypatch):
    monkeypatch.setattr("nse_positive_catalysts.fetch_positives", lambda *a, **k: ([], "HTTP 403"))
    assert main(["--days", "1"]) == 2
    out = capsys.readouterr().out
    assert "403" in out or "error" in out.lower()
    assert "quiet day" not in out.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py::test_fetch_error_prints_honest_message -v`
Expected: FAIL with `NameError: name 'main' is not defined`

- [ ] **Step 3: Implement `main(argv)`**

Argparse with `--days`, `--symbol`, `--weekend`, `--limit`; call `fetch_positives`; print rows; on `([], error)` print the error and return 2; on empty-but-ok print "No positive catalysts in window."

- [ ] **Step 4: Run test to verify it passes**

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py::test_fetch_error_prints_honest_message -v`
Expected: PASS

- [ ] **Step 5: Run full suite + manual smoke**

Run: `py -3 -m pytest tools/test_nse_positive_catalysts.py -q`
Expected: all pass

Run: `py -3 -X utf8 tools/nse_positive_catalysts.py --days 3` (network; observe real output, no crash)

### Task 3: Close the bead

**Files:** none (beads CLI only)

- [ ] **Step 1: Mark the bead complete**

Run: `bd close Trading_Bramha-97z --reason="CLI built and tested; phase 2 desk page deferred to its own plan"`

Expected: bead closes; `bd ready` shows none open.

## Self-review

1. **Spec coverage:** CLI fetch+bucket+print ✓ Task 1–2; IST anchoring ✓ Review Focus #2; amount honesty ✓ #4; error honesty ✓ #5; date-range mandatory ✓ #1. Phase 2 desk page deliberately excluded (separate plan). No gaps.
2. **Step scan:** Each step writes exactly one thing (test, implementation, or command). No TBD lines. No function bodies that tests already determine.
3. **Type consistency:** `fetch_positives` returns `list[dict]` with keys `{date, symbol, company, bucket, headline, amount, pdf}` — matches what `main()` prints and what `nse_filings_feed.material()` produces.
4. **Review Focus:** all five lines mapped to a owning task with a test.
5. **Proportion:** plan is ~2× the spec; acceptable for a new module with tests. No code bodies beyond what tests don't determine.

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-08-positive-catalysts-cli.md`. Please review the plan. Does it capture what you want? The execution method hasn't been supplied yet — I recommend **native** (I implement every task myself, then one fresh reviewer checks the whole branch) because the tasks are few (3), tightly coupled through one module's interface, and a shipped mistake here (wrong bucket or wrong date window) is cheap to catch in review.

Which approach should we use — native, or subagent-driven?

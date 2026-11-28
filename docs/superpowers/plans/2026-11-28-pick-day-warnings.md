# Pick-Day Warnings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store four pick-day warning flags per audited pick and show them, with the four existing pick-day lessons, as a "Pick-day warnings" group on the Recommendation Audit's Lessons tab.

**Architecture:** A pure helper in `tools/rec_audit.py` computes the flags from bars up to the pick day; `episode_outcome` stores them as columns (the nightly job rewrites `audit_episodes`, so no migration). `tools/rec_audit_replay.py` turns True flags into ✗ lessons and tags every lesson as "pick day" or "after entry"; the Lessons tab shows that column, pick-day group first.

**Tech Stack:** Python 3.14, pandas, Streamlit 1.58, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-pick-day-warnings-design.md`

## Global Constraints

- Flags use only bars dated ≤ the pick day `P`; nothing after `P` may change them.
- Each flag is `True`, `False` or `None` (not computable). Never guess when history is short.
- No flag needs more than 35 bars up to `P`.
- Thresholds (untested priors, each with that comment): thin volume — close(P) ≥ 97% of the 20-bar max close and 5-bar mean volume < 70% of 20-bar mean volume; sector lagging — sector 20-session return − NIFTY 500 20-session return ≤ −3.0 pts; volatility expanding — ATR14(P) ≥ 1.5 × ATR14 20 sessions before P, ATR14 = 14-session simple mean of true range; pick-day spike — close(P)/close(P−1) − 1 ≥ 8%.
- Column names: `warn_thin_volume`, `warn_sector_lagging`, `warn_vol_expanding`, `warn_pick_spike`.
- Lesson ids / names: `THIN_VOLUME` "Rising on thin volume", `SECTOR_LAGGING` "Sector lagging at pick", `VOL_EXPANDING` "Volatility expanding", `PICK_SPIKE` "Pick-day spike". ✗ only, no ✓ counterpart.
- Pick-day lesson set: those four plus `CHASED`, `WARNING_IGNORED`, `ILLIQUID`, `NO_STOP`.
- No change to the rating, ranking, shortlist cards or any headline number.
- Run tests with `C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe -m pytest` from `tools/`.

## Review Focus

1. **Index series with zero volume** (sector indices and some thin stocks report volume 0): a 20-bar mean volume of 0 → `warn_thin_volume` is `None`, not `True`. Test in Task 1.
2. **A split or bonus on the pick day** (a ≥ 35% one-day move, `SPLIT_SUSPECT_PCT`): `warn_pick_spike` is `None`, the same guard `lessons()` applies to the entry gap. Test in Task 1.
3. **Sector bars that stop short of P or start after P−20 sessions, or sector `None`**: `warn_sector_lagging` is `None`. Test in Task 1.
4. **Flags read back from SQLite as 0/1, NaN or None** (older rows from before the first re-run have no column at all): `lessons()` fires a lesson only for a value equal to `True`/`1`, and ignores missing, NaN or 0. Test in Task 2.
5. **Look-ahead**: replacing every bar after P with different values leaves all four flags unchanged. Test in Task 1.

---

### Task 1: Pick-day flags in the audit engine

**Files:**
- Modify: `tools/rec_audit.py` (constants beside `ILLIQUID_TURNOVER_RS`, ~line 47; the pick-day block in `episode_outcome`, ~lines 218–226)
- Test: `tools/test_rec_audit.py` (reuse its `_bars` and `_ep` helpers)

**Interfaces:**
- Produces: `pick_day_flags(before: pd.DataFrame, market: pd.DataFrame | None, sector: pd.DataFrame | None) -> dict[str, bool | None]` returning exactly the four `warn_*` keys. `before` = the stock's bars with index ≤ P; `market` / `sector` may hold bars after P (the helper cuts them at `before.index[-1]`).
- Produces: `episode_outcome(...)` output gains the four `warn_*` keys whenever the pick has at least one bar ≤ P.
- Produces constants: `THIN_VOL_NEAR_HIGH = 0.97`, `THIN_VOL_RATIO = 0.70`, `SECTOR_LAG_PTS = -3.0`, `ATR_EXPANSION = 1.5`, `PICK_SPIKE_PCT = 8.0`.

- [ ] **Step 1: Write the failing tests** in `tools/test_rec_audit.py`, all calling `ra.pick_day_flags` on `_bars(...)` frames:
  - `test_thin_volume_fires_near_high_on_fading_volume`: 30 bars rising to a high on the last bar; volume 1e6 for bars 1–25 and 5e5 for the last 5 → `warn_thin_volume is True`.
  - `test_thin_volume_false_on_normal_volume` (flat volume 1e6) → `False`; `test_thin_volume_false_when_far_below_high` (last close 90% of the 20-bar max, fading volume) → `False`.
  - `test_thin_volume_none_on_zero_volume` (`vol=0`) → `None`; with only 15 bars → `None`.
  - `test_sector_lagging`: 25 sector bars falling 6% over the last 20 sessions vs a flat market → `True`; sector −1% vs flat → `False`; `sector=None` → `None`; sector with only 10 bars ≤ P → `None`.
  - `test_vol_expanding`: 40 bars where the last 14 bars' range (high−low) is 2× the range of bars −35…−21 → `True`; constant range → `False`; 30 bars → `None`.
  - `test_pick_spike`: last close +9% on the previous → `True`; +7% → `False`; +40% → `None` (split guard); 1 bar → `None`.
  - `test_flags_ignore_bars_after_pick_day`: build 60 bars, P = bar 40; flags from `episode_outcome(_ep(rec=P), bars, market, sector=...)` equal the flags after overwriting bars 41–59 (stock, market and sector) with doubled prices and 10× volume.
  - `test_episode_outcome_stores_warn_columns`: `episode_outcome` output has all four `warn_*` keys.

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest test_rec_audit.py -k "thin_volume or sector_lagging or vol_expanding or pick_spike or warn or after_pick_day" -v`
Expected: FAIL with `AttributeError: module 'rec_audit' has no attribute 'pick_day_flags'`.

- [ ] **Step 3: Implement `pick_day_flags` and the constants in `tools/rec_audit.py`**, then call it in `episode_outcome` right after `before` is computed: `out.update(pick_day_flags(before, market, sector))`. Sector and market 20-session returns are close(last bar ≤ P) / close(21st-last bar ≤ P) − 1 on each series' own bars; both need ≥ 21 bars ≤ P. Each constant carries a one-line `# untested prior` comment. True range uses the previous bar's close; ATR at P = mean TR of the last 14 bars, ATR "20 sessions before" = mean TR of the 14 bars ending 20 bars before P.

- [ ] **Step 4: Run the new tests, then the whole audit suite**

Run: `python -m pytest test_rec_audit.py test_rec_audit_job.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/rec_audit.py tools/test_rec_audit.py
git commit -m "feat(rec-audit): store four pick-day warning flags per pick"
```

### Task 2: Pick-day lessons and the `when` column

**Files:**
- Modify: `tools/rec_audit_replay.py` (`LESSON_NAMES` ~line 524, `lessons()` ~line 541, `lesson_table()` ~line 597)
- Test: `tools/test_rec_audit_replay.py`

**Interfaces:**
- Consumes: the four `warn_*` keys from Task 1, read from an episode row (dict or `pd.Series`).
- Produces: `PICK_DAY: frozenset[str]` (the eight ids); `WARN_LESSONS: dict[str, str]` mapping column → lesson id; `lessons()` emits `{"id", "ok": False, "text"}` per fired flag; `lesson_table()` gains a `when` column ("pick day" / "after entry"), ordered pick-day rows first, then the current `pct_losers`, `pct_all` sort within each group.

- [ ] **Step 1: Write the failing tests** in `tools/test_rec_audit_replay.py`, on a judged episode dict that already yields lessons (has `ret_21`, `entry_px`, `close`):
  - `test_warn_flags_become_lessons`: `warn_thin_volume=True, warn_pick_spike=True` → ids `THIN_VOLUME` and `PICK_SPIKE` present, both `ok is False`; text equals the `LESSON_NAMES` entry.
  - `test_warn_flags_only_fire_on_true`: values `False`, `0`, `None`, `float("nan")`, and the key absent → none of the four ids; value `1` → fires.
  - `test_lesson_table_tags_when`: a two-pick frame (one failure with `warn_sector_lagging=True`, one winner without) → the `SECTOR_LAGGING` row has `when == "pick day"`, an after-entry lesson row has `"after entry"`, and every "pick day" row sorts before every "after entry" row.

- [ ] **Step 2: Run them to verify they fail**

Run: `python -m pytest test_rec_audit_replay.py -k "warn or when" -v`
Expected: FAIL (`THIN_VOLUME` not emitted; `KeyError: 'when'`).

- [ ] **Step 3: Implement** the four `LESSON_NAMES` entries, `PICK_DAY`, `WARN_LESSONS`, the emission at the end of `lessons()` (fires only when the value `== True`; `1 == True` holds, NaN and None do not), and the `when` column plus group-first sort in `lesson_table()`.

- [ ] **Step 4: Run the replay suite**

Run: `python -m pytest test_rec_audit_replay.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/rec_audit_replay.py tools/test_rec_audit_replay.py
git commit -m "feat(rec-audit): pick-day warnings as lessons, tagged pick day vs after entry"
```

### Task 3: Lessons tab shows the pick-day group

**Files:**
- Modify: `tools/desk_pages/rec_audit_page.py` (`_lessons_tab`, ~lines 420–440)

**Interfaces:**
- Consumes: `lesson_table()`'s `when` column and order from Task 2.

- [ ] **Step 1: Add the column and caption.** In the `st.dataframe` call add `"when": "When"` to `column_config`, and place `when` as the first column. Append one sentence to the tab's caption: "Pick-day warnings use only what the desk knew on the pick day; they are listed first."

- [ ] **Step 2: Run the page and audit suites**

Run: `python -m pytest test_rec_audit_page.py test_rec_audit.py test_rec_audit_replay.py test_rec_audit_job.py -q`
Expected: all pass.

- [ ] **Step 3: Fill the new columns and check in the browser.** Start the `dashboard-fresh` config (:8502), open `?nav=page&page=Recommendation%20Audit`, press "↻ Re-run" (about 3 minutes; it rewrites `audit_episodes` with the `warn_*` columns), then open the Lessons tab. Expected: a "When" column; pick-day rows first, including any of the four new lessons that fired, each with % of losers, % of winners and lift; no server errors in `preview_logs`.

- [ ] **Step 4: Commit**

```bash
git add tools/desk_pages/rec_audit_page.py
git commit -m "feat(rec-audit): Lessons tab groups pick-day warnings first"
```

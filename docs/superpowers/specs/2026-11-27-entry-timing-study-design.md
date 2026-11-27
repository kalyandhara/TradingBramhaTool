# B-208 — Entry-timing study (counterfactual entry) — design

**Date:** 2026-11-27 · **Status:** NOT RUN — superseded 2026-11-27. The owner chose to use the
exploratory study built the same day in VS Code (`tools/counterfactual_entry_study.py`,
`reports/audit/counterfactual_study_report.md`) as the result. That run was not pre-registered
and counts every pick separately, so its numbers are a lead, not a B-208 verdict. This design
stays as the confirmatory study to run if the question is reopened; Hold 2 has never been tested.
**Roadmap:** item #3 of the forensic-analytics roadmap ("Recommendation Audit — forensic analytics roadmap" doc)

## Intent

The Recommendation Audit enters every pick at the **next session's open** after the pick
date (`rec_audit.episode_outcome`). The owner wants to know whether *when* a pick is entered
is part of why picks fail — motivated by cases like ATALREAL (picked near its high, then broke
down) — and whether a different entry rule would have done better **across all picks**, not in
one hand-picked case.

This is a **one-time, pre-registered study** (decided 2026-11-27), not a live feature. It
answers one question: *would waiting, or waiting for confirmation or a pullback, have beaten
the desk's actual next-open entry on the same picks?* The entry plan changes only if a rule
passes the verdict rule below, and even then through a separate follow-up item.

The desk is a research desk, not a trading system: a measured null is a useful result and is
recorded as such.

## Goals

- Re-score every judged Opportunity-shortlist pick under three tested entry rules and three
  reported-only rules, using only data already in `tools/rec_audit.db`.
- Compare each rule with the next-open entry **on the same picks** (paired), by 21-session
  excess return vs NIFTY 500.
- Report the stop-hit rate against the pick-day 20-session low for every rule.
- For the two rules that can skip a pick, show how the skipped picks did under next-open entry,
  so "better timing" can be told apart from "it skipped the losers".
- Produce a verdict per tested rule from a rule fixed before any number is run.

## Non-goals

- No change to `rec_audit.py`, `rec_audit_job.py`, the nightly `rec_audit` job, the
  Recommendation Audit page or Pick replay.
- No per-pick counterfactual display (that waits for a BETTER ENTRY verdict).
- Hidden Treasures and raw scanner-hit sources are out; Opportunity shortlist only.
- No exit-rule, target or stop-placement changes; the stop is used only as a measured rate.
- No transaction costs: every rule makes at most one round trip per pick, so costs shift every
  traded rule's returns equally against next-open entry.

## Anti-goals (a failure even if it runs)

- Tuning any parameter (the 2-session delay, the 5-session pullback window, the 20 EMA, the
  20-session low, 21 sessions, the floors) after seeing a number. They are fixed here.
- Reading a single pick's counterfactual as a lesson.
- Showing a probability or confidence figure anywhere.
- Fetching data. Everything comes from `rec_audit.db`; if something is missing, the pick is
  excluded and counted.

## Constraints

- Data: `audit_episodes` (opportunity source; 813 picks, 564 judged at 21 sessions on
  2026-11-27) and `price_bars` (daily OHLCV for 2,407 symbols incl. NIFTY 500 `^CRSLDX`,
  2026-06-01 → present). Read-only (`file:…?mode=ro`).
- Only 154 of the 564 judged picks have a stored stop; every pick has bars to compute its
  pick-day 20-session low. So the study's stop/hold level is the **pick-day 20-session low**
  (the audit's own default stop, `low20_at_rec`), recomputed from bars the same way.
- Sample: ~13 entry weeks. Significance is computed over **entry-week means**, the desk's
  standard (`rec_audit.weekly_t`), because picks entered the same week move together.
- Interpreter: `C:/Users/Owner/AppData/Local/Programs/Python/Python314/python.exe`
  (scipy 1.18 available for the t-distribution p-value).
- The as-of date and paired-set size are recorded in the pre-registration before the run.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **1. Standalone pre-registered study script** reading `rec_audit.db` | Leaves the audit engine and nightly job untouched; run once, result fixed. A passing rule needs a separate step to go live. | **Chosen** (owner, 2026-11-27) |
| 2. Entry-rule parameter in `episode_outcome`, counterfactual columns stored nightly | Always current, but changes the code behind the page's headline before anything is known, adds nightly work, and a measurement that keeps updating invites re-checking until something looks good. | Rejected |
| 3. Score each rule against the B-183 block-bootstrap no-edge baseline | Answers "does this rule beat random entry?", not "would waiting have beaten what the desk did?"; much heavier. | Rejected |

## Definitions (fixed)

For one pick:

- **Pick day** `P` = the episode's `rec_date`. Its bars = that symbol's `price_bars`.
- **Session i** (i ≥ 1) = the i-th trading bar strictly after `P` (as `episode_outcome`'s
  `after.index[i-1]`).
- **Pick-day 20-session low** `L20` = min `low` of the last 20 bars up to and including `P`.
- **Pick-day 20 EMA** `E20` = 20-span EMA of `close` (`ewm(span=20, adjust=False)`) up to and
  including `P` (same as the audit's `ext_vs_ema20` computation).
- **Window from entry session s** = sessions s … s+20 (21 sessions). Exit = close of
  session s+20.
- **Return** = exit close / entry price − 1. **NIFTY 500 return** = `^CRSLDX` close on the exit
  session / its open on the entry session − 1 (`rec_audit._window_ret`). **Excess** = return −
  NIFTY 500 return, in percentage points.
- **Stop hit** = any `low` ≤ `L20` in the rule's 21-session window, from its entry session.

## Entry rules

| Rule | Entry session and price | Can skip? | Tested? |
|---|---|---|---|
| **Base** (today) | Session 1, at its open | No | Reference |
| **Delay 2** | Session 3, at its open | No | **Yes** |
| **Hold 2** | Session 3, at its open — only if the closes of sessions 1 and 2 are both > `L20`; else no trade | Yes | **Yes** |
| **Pullback 20 EMA** | First session j in 1…5 with `low` ≤ `E20`; price = min(open_j, `E20`) (a gap below fills at the open); none in 5 sessions → no trade | Yes | **Yes** |
| Delay 1 | Session 2, at its open | No | Reported only |
| Delay 3 | Session 4, at its open | No | Reported only |
| Close 1 | Session 1, at its close (window sessions 1 … 21, exit close of session 21) | No | Reported only |

For Pullback, the NIFTY 500 leg runs from the fill session's open (a stated approximation: the
stock fills intraday at `E20`; daily bars cannot place the index at that moment). For Close 1,
the NIFTY 500 leg runs from session 1's close.

## Sample (the paired set)

A pick is in the paired set when all of these hold:

1. Opportunity source, `ret_21` not null (judged), no `data_suspect_date`.
2. At least 25 sessions of bars after `P` (the latest any rule can need: Pullback fill on
   session 5, plus 20).
3. At least 20 bars up to and including `P` (for `L20` and `E20`).
4. NIFTY 500 (`^CRSLDX`) has bars on every session date 1 … 25 (see settled call 3).

Every rule is evaluated on this one set. Exclusions at each step are counted and reported.

## Measures

Per pick and rule: `d = excess_rule − excess_base` (traded picks only for Hold 2 / Pullback).

Per rule, reported:

- traded picks, entry weeks, share of the paired set traded;
- mean and median `d`; mean excess under the rule and under Base on the same picks;
- stop-hit rate under the rule vs Base on the same picks;
- for Hold 2 and Pullback: Base excess (mean, median, n) of **skipped** picks vs **traded**
  picks;
- entry-week t: `d` averaged per entry week (week of the **Base** entry date, so every rule
  groups a pick the same way), t over those weekly means (`rec_audit.t_stat` on the weekly
  series), two-sided p from Student's t with (weeks − 1) degrees of freedom;
- thirds: entry weeks split chronologically into three groups as equal as possible; mean `d`
  per third.

Holm correction across the **three tested rules only**; reported-only rules show the same
numbers with no p-value claim.

## Verdict rule (fixed in advance)

| Verdict | Condition | Action |
|---|---|---|
| **BETTER ENTRY** | mean `d` > 0; Holm p < 0.05; ≥ 100 traded picks and ≥ 8 entry weeks; mean `d` > 0 in ≥ 2 of 3 thirds | File a follow-up item to change the entry plan; the per-pick view may then be built. Nothing changes in this study. |
| **WORSE ENTRY** | Same conditions with mean `d` < 0 (and < 0 in ≥ 2 of 3 thirds) | Record it; next-open entry stands. |
| **NO DIFFERENCE** | Floors met; not significant or not stable | Record as a measured null. |
| **THIN** | Below the floors | Re-run once more picks mature (a new pre-registered run, not a re-check of this one). |

Ships regardless of the result: the script, its tests, the pre-registration and the result page.

## Prior (stated before the run)

All three tested rules come out NO DIFFERENCE. If one separates, Hold 2 is the likeliest to
show a positive mean `d`, mostly through what it skips — which the skipped-vs-traded
comparison will show.

## Deliverables

1. `tools/entry_timing_study.py` — pure functions (rule entries, window excess, paired set,
   weekly t, thirds, Holm, verdict) plus a CLI that reads `rec_audit.db` read-only, prints the
   result table and writes `tools/cache/b208_entry_timing.json` (force-added, as earlier
   studies' result JSONs).
2. `tools/test_entry_timing_study.py` — hand-built bars covering each rule's entry, the skip
   cases, the gap-below pullback fill, the paired-set exclusions and the verdict table.
3. `trading-wiki/wiki/analyses/Entry-Timing-Pre-Registration.md` — this design's rules,
   floors, verdict table and prior, plus the as-of date and paired-set size, **committed before
   the run**.
4. After the run: `trading-wiki/wiki/analyses/Entry-Timing-Result.md`, a `named_studies`
   entry with the verdict, the B-208 row in `analyses/Open-Backlog.md`, index and log updates,
   then `python tools/claims_lint.py`.

## Calls settled in the builder check (designer's calls, 2026-11-27)

1. **Frozen as-of.** `rec_audit.db` changes every night. The pre-registration names an as-of
   date; the script takes `--as-of YYYY-MM-DD`, cuts every symbol's and NIFTY 500's bars at that
   date, and selects picks from the audit run for that date. A later re-run is a new
   pre-registration.
2. **Sanity check on Base.** The Base excess recomputed by the script must match the stored
   `excess_21` for the same pick (|diff| < 0.01 pp); the run stops and lists mismatches if more
   than 1% of the paired set differs. This proves the study measures what the audit measures.
3. **NIFTY 500 coverage.** Paired-set condition 4 becomes: `^CRSLDX` has bars on every session
   date 1 … 25 the pick's rules can use. A pick failing this is excluded and counted, so no rule
   has a missing `d` inside the paired set.
4. **Pullback when price is already below the 20 EMA.** If session 1's open is at or below
   `E20`, Pullback fills at session 1's open — the same as Base, so `d` = 0. This is the rule as
   written, not a defect; the result reports how many Pullback fills were on session 1 at the
   open.
5. **Thirds with 13 weeks.** `numpy.array_split` over the chronologically sorted entry weeks
   (13 → 5, 4, 4).
6. **Holm family.** Always the three tested rules, even when one is THIN (conservative; a THIN
   rule cannot pass anyway).
7. **Bars and symbols.** Load through `rec_audit_job.bars_for`, which maps NSE symbols to the
   cache's keys (fix `f5feb1d`), rather than querying `price_bars` by raw symbol.

## Left to the builder

- Module layout inside the script, function names, JSON shape, CLI flags.
- How to load bars (reuse `rec_audit_job.bars_for` / `load_latest` or a direct read-only query).
- Exact markdown layout of the result page, following `Plan-Odds-Baseline-Measured.md`.

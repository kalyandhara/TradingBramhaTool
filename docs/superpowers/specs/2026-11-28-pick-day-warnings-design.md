# Pick-day warnings on the Lessons tab — design (short)

**Date:** 2026-11-28 · **Status:** approved by the owner 2026-11-28
**Roadmap:** item #2 ("Missed warnings, done properly") of the forensic-analytics roadmap doc

## Intent

Answer "could we have known on the pick day?" with flags computed only from what the desk knew
then, judged across all picks by how much more often they appear in losers than in winners.
Audit only for now (owner, 2026-11-28): the flags explain past picks on the Lessons tab. A card
line on live shortlist picks is a later step, and only for a flag that clears an agreed bar.

## Goals / non-goals / anti-goals

- **Goal:** four new pick-day flags, stored per pick by the nightly audit, shown with the four
  existing pick-day lessons as a "Pick-day warnings" group on the Lessons tab, each with share
  of losers, share of winners and lift.
- **Non-goals:** no shortlist-card or Scanner Hub change; no change to the rating or ranking; no
  pass/fail verdict or pre-registration (descriptive, like the existing lessons); no new fetch.
- **Anti-goals:** a flag computed with any bar after the pick day; a flag guessed when history is
  too short; presenting a lift as a probability or as causal.

## Constraints

- `price_bars` starts 2026-06-01 and the first picks are 2026-07-31, so the earliest picks have
  about 40 sessions of history. Every flag needs ≤ 35 bars up to the pick day; a 200-day average
  is out. When a flag cannot be computed, its column is empty (None) and it is not counted.
- `episode_outcome` already receives the stock's bars, NIFTY 500 (`market`) and the pick's
  sector-index bars (`sector`, None when `SECTOR_INDEX` has no index for the sector).
- `audit_episodes` is rewritten each run (`to_sql(..., if_exists="replace")`), so new columns
  need no migration.
- Thresholds are untested priors, stated as such next to the constants (as `ENTRY_GAP_PCT` and
  the post-mortem constants are).

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| **1. Store the flags in `episode_outcome` (nightly)** | Matches how Lessons works (stored row, instant over every pick); one more additive engine change | **Chosen** (owner, 2026-11-28) |
| 2. Compute on the Lessons tab from bars at render | No engine change, but bars for 800+ picks per visit, caching, lesson logic in two places | Rejected |
| 3. Standalone study script + report | Fastest, but the result is not on the Lessons tab | Rejected |

## The flags (fixed)

`P` = pick day; "bars" = the stock's bars up to and including `P`. Column names in `audit_episodes`:

| Column | True when | Needs |
|---|---|---|
| `warn_thin_volume` | close(P) ≥ 97% of the max close of the last 20 bars, **and** mean volume of the last 5 bars < 70% of mean volume of the last 20 bars | 20 bars with volume |
| `warn_sector_lagging` | sector index 20-session return − NIFTY 500 20-session return ≤ −3.0 pts, both measured close(P−20 sessions) → close(P) on each series' own bars | 21 bars of the sector index and NIFTY 500 up to `P` |
| `warn_vol_expanding` | ATR14(P) ≥ 1.5 × ATR14 20 sessions before `P` (ATR14 = 14-session simple mean of true range, TR = max(high−low, |high−prev close|, |low−prev close|)) | 35 bars |
| `warn_pick_spike` | close(P) / close(P−1) − 1 ≥ 8% | 2 bars |

Each column is True, False, or None (not computable). Constants live in `rec_audit.py` beside the
post-mortem constants, each with a one-line "untested prior" comment.

## Lessons tab

- `rec_audit_replay.lessons()` emits a ✗ lesson for each flag that is True, with ids
  `THIN_VOLUME`, `SECTOR_LAGGING`, `VOL_EXPANDING`, `PICK_SPIKE` and plain names in
  `LESSON_NAMES` ("Rising on thin volume", "Sector lagging at pick", "Volatility expanding",
  "Pick-day spike"). No ✓ counterpart.
- A `PICK_DAY` set names the eight pick-day lesson ids (the four new plus `CHASED`,
  `WARNING_IGNORED`, `ILLIQUID`, `NO_STOP`). `lesson_table` adds a `when` column ("pick day" /
  "after entry") and the Lessons tab shows the pick-day group first, under its own caption. The
  lift arithmetic is unchanged.
- Pick replay's per-pick "Lessons detected" list shows the new lessons like any other.

## Tests

- Hand-built bars for each flag: fires, does not fire, and too little history → None.
- No look-ahead: changing any bar after `P` leaves all four flags unchanged.
- `lessons()` emits the new ids only for True flags; `lesson_table` tags them "pick day".
- The existing audit, replay and page suites keep passing.

## Left to the builder

Helper layout in `rec_audit.py`, the exact caption wording on the tab, test fixture shapes.

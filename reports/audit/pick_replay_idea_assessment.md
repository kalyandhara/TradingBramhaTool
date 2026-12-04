# Pick Replay — Recommendation Audit Idea Assessment

Date: 2026-11-30
Subject: 15 ideas from the Pick replay list, assessed against what `rec_audit.db` already stores and computes.
Source: `tools/rec_audit_job.py` output (nightly), `rec_audit.db`, plus the three 2026-11-29 study reports.

## What the desk already stores

`rec_audit.db` holds 77 columns for each of **813 opportunity picks**, of which **564 are judged at 21 sessions**. It also keeps:

- **Daily bars for 2,407 symbols from 2026-06-01**, including the NSE sector indices (`^CNXIT`, `^CNXMETAL`, …).
- **Nightly re-score rows** — rating drift, a confidence-decay curve, and the `D` marker — running only from 2026-11-26 (forward-only; never in IST hours).

Most of the 15 ideas therefore need no new data fetch.

---

## Already built, at least partly

| # | Idea | What exists |
|---|------|-------------|
| 11 | Score heatmap | "Rank band" slice on the What worked tab, with the `t` reliability number and a minimum-sample-size check. |
| 15 | Feature leaderboard | Slices by scanner family, sector, risk flags, regime and model version, plus the Proposed changes log (requires n ≥ 30, t ≥ 2, ≥ 2 monthly batches). |
| 6 | Probability decay | The nightly re-score: rating drift, confidence-decay curve, `D` marker. Tracks a *rating*, not a probability, and only from 2026-11-26. |
| 1 | Confidence decomposition | `rating_detail` splits the score into Minervini / technofunda / CANSLIM checks and EW confidence. Stored nightly, but only for picks since 11-26. |
| 4 | Regime attribution | A "Market regime" slice using the verdict label only. No breadth or volatility dimensions yet. |
| 2 | Missed warnings | The Lessons tab, with ✗ lessons and their lift. Most lessons look at what happened *after* entry, so they are not true "beforehand" warnings. |
| 12 | Stop quality | B-183 plan-odds, B-206 disaster stop, `exit_plan.py`. Tested across all picks together, not tuned per pick. |
| 13 | Timeframe agreement | B-96 (pivots across five timeframes), but nothing saved per pick. |

---

## Worth building next, from stored data

**3 — Counterfactual entry.** Re-run every judged pick with entry 1, 2, or 3 sessions later, or on a pullback to the 20 EMA; compare median excess return and stop-hit rate across all picks. ATALREAL is the extreme case (gapped up into the pick, broke down after). This answers whether waiting for confirmation would have helped. Pre-register it like the B-studies, since a "wait N days" rule would change the process. *Already produced:* `reports/audit/counterfactual_study_report.md` (n = 559 mature episodes; T0–T5 and pullback entries all show negative median excess returns, ~16% stop hit).

**2 — Pick-day warning detector (done properly).** Flags computed only from bars up to the pick day: volume divergence before entry, sector index below its 200 EMA, an ATR spike, distance above the 20 EMA. Each flag gets a loser-vs-winner lift, the same way the Lessons tab works. A flag only counts if it shows up more often in losers. *Already produced:* `reports/audit/pick_day_warning_study_report.md` (n = 804; e.g., Chased >10% above EMA20 → 37.16% failure vs 30.64% not chased).

**5 — Sector rotation.** Each sector's rank by relative strength 10 and 5 days before the pick and on the pick day, from the stored sector-index bars. Shows whether picks in sectors already falling did worse. *Already produced:* `reports/audit/sector_rotation_study_report.md` (n = 804; Q1 weakest sectors 44.28% failure vs Q4 strongest 16.84%).

After those, regime attribution (#4) can add breadth and volatility dimensions; breadth now has a history from today's breadth work.

---

## Not as written

**Invented precision ("74% → 48%", "82% of similar setups failed", "Confidence: 87%").** The desk has **no calibrated probability** for a pick. The audit's headline is not statistically significant yet (entry-week t = −0.66 over 13 entry weeks). Showing percentages like these would put invented precision on the cards. The honest version is a lift or hit rate *with its sample size*.

**9 — Similar historical cases.** With 564 judged picks over ~4 months, "nearest matches" would be a handful of cases from the same market phase. Worth revisiting at a few thousand picks.

**10 — Opportunity cost against the best alternative.** Comparing with the candidate that did best afterwards always looks terrible, because it is picked with hindsight. The fair versions already exist: equal-weight NIFTY 500 baseline, or top ranks against the rest of the same day's list.

**12 — Per-pick suggested stop ("would have survived").** That fits the stop to the outcome. Stop rules must be tested across all picks, which B-183 and B-206 did.

**8 — Root-cause narrative.** The local LLM could write a "crash report" from the lessons and warnings above. It should come *last*, once those inputs exist, and without a confidence figure.

**14 — Institutional footprint.** Needs per-stock delivery % history, which the desk does not store.

---

## Bottom line

Asking "why did this pick fail, and could we have known beforehand?" is the right direction. About half of the 15 ideas exist in some form already; three are worth building now from data already on disk (counterfactual entry, pick-day warnings, sector rotation — all three already have 2026-11-29 study reports); and several would need numbers the desk hasn't measured yet (calibrated pick probability, delivery % history, per-pick stop tuning).

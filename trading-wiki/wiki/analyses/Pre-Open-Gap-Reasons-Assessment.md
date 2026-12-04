---
title: "Pre-Open Gap Reasons — Assessment (card + ontology impact nodes)"
category: analysis
tags: [pre-open, gaps, call-auction, filings, ontology, impact-nodes, local-llm, assessment, timezone, retention]
timeframe: intraday
created: 2026-11-29
updated: 2026-11-29
sources: 1
related: [analyses/Open-Backlog, analyses/Intraday-Store, analyses/Policy-Event-Study-Result, analyses/Daily-Pipeline-Morning-Report-Roadmap]
---

# Analysis: Pre-Open Gap Reasons — Assessment (2026-11-29)

> [!summary] Verdict
> **Buildable on free NSE data, and worth building, but only in an honest form.** On the live auction of
> **30-Nov-2026**, only **5% of the ≥2% gappers had a material NSE filing** in the window before the auction,
> and 9% had any filing at all. Among liquid names (auction value ≥ ₹1 Cr) those figures were 21% and 29%.
> The reference card claims "22 of 22 with identified reasons". A card that is honest about where its
> reasons come from will mostly say **"no reason on record"**, and that is useful in itself.
> The same session showed that a **corporate-action gate is mandatory**: TECHM printed −49.8% and INTERARCH
> −79.7% in NSE's own feed, and both were ex-date artefacts (a 1:1 bonus and a ₹10→₹2 split).
> **Placement: Home → "What moved today"**, as a new lens next to the cause-attributed volume spikes.
> **Ontology: there is none in the desk yet.** This is the place to start a small one.
> **This is a study only. Nothing has been built or committed.**

## Thesis

The user shared a third-party "Pre-Open Gaps Analysis" card with these columns: Symbol | Reason | Gap % | MCap Cr |
T/O Cr | T/O Avg. Rows are grouped Up/Down and the footer reads "AI-generated summary. Verify with official
filings". The user ranks the **Reason** column first, and wants each major reason to become an
**ontology impact node** linked to symbol, sector and theme.

This assessment covers whether that can be built honestly on this desk, and what it would take. The question is
not edge: this desk is a research desk, not a trading system. A gap with a reason is context. Whether reasons
predict anything is a separate, pre-registered question (§8).

## 1. What already exists

| Piece | Where | State | Reuse |
|---|---|---|---|
| Pre-open auction plan (3 phases) | `docs/superpowers/plans/2026-10-22-pre-open-analysis.md` | parked 2026-10-22, never built | **High.** Tasks 1–4 (parse, store, capture, screens) carry over almost unchanged |
| Market-wide filings stream | `tools/nse_filings_feed.py` (`fetch`, `material`, `BUCKETS`, `amount_from`) | built, tested | **Core of the reason pipeline** |
| Per-symbol announcements | `tools/nse_announcements.py` | built | fallback |
| Cause taxonomy for a move | `tools/volume_anomaly.py` (`CORPORATE_ACTION / PROP_CHURN / DEAL_DRIVEN / UNEXPLAINED`, `match_announcements`, `filing_headline`) | built, on Home | **Same question, already answered for volume spikes.** Gap reasons should share this vocabulary |
| Bulk/block deals | `filings_watch.load_deals` (NSE bulk.csv / block.csv) | built | Tier-1b reason |
| Local LLM reader | `tools/local_llm.py` + `tools/filing_reader.py` (qwen3-4b, `/no_think`, temp 0, `llm_reads.db`, `PROMPT_V`) | built | summariser only (§3) |
| Canonical sectors | `tools/sectors.py` (NSE macro is canonical; unmapped = None) | built | sector edges |
| Global/commodity quotes | `tools/market_brief.py QUOTE_ROWS` (Brent, Gold, US futures, DXY, USD/INR) | built | needs silver/copper/aluminium rows for Tier-3 cues |
| Session-state clock | `dashboard_app` `PRE-OPEN` state via `ZoneInfo(IST)` | built | auction labelling |
| Policy event store | `data/events/policy_events.csv` (B-184) | built | the nearest thing to an event node; shape reference |
| **Ontology / knowledge graph** | none | **does not exist** | grep for `ontology` / `knowledge graph` / `impact node` / `node_type` finds only the marketontology.com review behind B-184. The wiki's `[[links]]` are a graph for documents, not for data |

## 2. Data sources: free vs gated, and reliability

Probed live on **30-Nov-2026 09:58 IST** (Sun 23:28 EST), read-only, through `nse_shareholding_fetch._new_session()`:

| Source | Endpoint | Free? | Live result | Reliability / caveats |
|---|---|---|---|---|
| **NSE pre-open, F&O** | `/api/market-data-pre-open?key=FO` | free, cookie warm-up only (no login) | 200, **218 rows**, `lastUpdateTime 30-Nov-2026 09:08:16` | High. Has `marketCap`, IEP, buy/sell qty, ATO. `prevClose` is **not** adjusted for corporate actions |
| **NSE pre-open, all cash** | `?key=ALL` | free | 200, **2,348 rows** (EQ 2146, BE 123, SM 36, BZ 27…); 324 with \|gap\| ≥ 2% | High for IEP/qty. **`marketCap` is "-"** on this key. Many illiquid prints sit at a band (19 rows at exactly ±5%, 4 at ≥9.9%) |
| `key=NIFTY` | — | — | empty (33 bytes, 2026-10-22) | not usable; index filters come from `nse_universe.symbols()` |
| **NSE corporate actions** | `/api/corporates-corporateActions?index=equities&from_date=&to_date=` | free | 200: `TECHM Bonus 1:1` and `INTERARCH FV split 10→2`, both ex 30-Nov | High, and **mandatory** (§3 T0). The desk has no fetcher for this yet |
| **NSE filings stream** | `/api/corporate-announcements?index=equities&from_date=&to_date=` | free | 429 filings between 27-Nov 15:30 and 30-Nov 09:08 IST; 105 material after `material()` | High that a filing exists. The amount is usually only in the PDF |
| Bulk / block deals | `bulk.csv` / `block.csv` (latest session) | free | (not re-probed) | Medium. Published after the close, so they explain the *next* morning's gap |
| Global cues / commodities | yfinance (`BZ=F`, `GC=F`, add `SI=F`, `HG=F`, `ALI=F`) | free, unofficial | — | Medium. Yahoo bars can go stale (`max_bar_age_days`). **Correlation, not causation** |
| BSE announcements | `api.bseindia.com` | free, header-sensitive | not probed | Medium. Only adds coverage for BSE-only names; NSE coverage is enough to start |
| News (Moneycontrol, ET, X) | scraping | ToS-grey / gated | — | **Low, deferred.** No licensed free Indian news API. Do not scrape |
| MCap for ALL-key rows | yfinance `fast_info` (7-day cache) or issued shares × IEP | free | — | Medium. Fetch only for the ≤40 displayed rows |
| T/O Avg | bhavcopy history (already the desk's same-day source; see `volume_anomaly` on why yfinance is not) | free | — | High |

**Does the snapshot persist?** At 09:58 IST the endpoint was still serving the **09:08** snapshot, and the
2026-10-22 probe saw the same. The parked plan records that a weekend or holiday call returns the previous
session. So one capture at any time between 09:08 IST and the next 09:00 IST gets the final auction.
*Still to verify:* that it holds right up to the next pre-open (probe once at about 07:00 ET). **NSE keeps no
history of this endpoint**, so a day that is not captured is lost for good. That matters for retention (§7).

## 3. Reason pipeline, ranked by trust

Every reason row carries `tier`, `source`, `source_ref` (filing key / PDF URL / ticker), `derivation`
(rule id or `model@vN`) and `confidence`. **The card shows the tier as a badge.** Inferred reasons are written as
*"Likely: …"*, never as fact. **The reason window is strict:** from the previous session's 15:30 IST to the
auction's own `lastUpdateTime`. A filing made after 09:08 is shown as "later today", never as the reason
(no look-ahead).

| Tier | Badge | Source | Example (30-Nov) | Confidence | Fact or inference |
|---|---|---|---|---|---|
| **T0 Mechanical** | `EX-DATE` | NSE corporate actions | TECHM "Ex-bonus 1:1 — adjusted gap +0.4%" (raw −49.8%); INTERARCH "Ex-split 5:1 — adjusted +1.4%" (raw −79.7%) | **certain** | Fact. **Re-computes the gap before any other tier runs.** Without it the top of the "Gapping Down" list is two artefacts |
| **T1 Filed** | `FILED · ORDER_WIN` | `nse_filings_feed.material()` in the window, matched by symbol | KEC +5.1% → "Bagging/Receiving of orders"; E2E +4.1% → order win; APLAPOLLO +3.0% → M&A bucket | high that the filing exists, **medium-high** that it caused the gap | Filing on record is a fact. Causation is inferred, so the wording is "Filed: …", not "because" |
| **T1b Deal** | `DEAL` | prior session's bulk/block deals | — | medium | Fact that the deal happened. Its effect is inferred |
| **T2 Cluster** | `CLUSTER · Metals` | the auction itself: ≥ k names in one canonical sector (`sectors.py`) gapping the same way | the reference card's silver/copper/aluminium block (SILVERBEES, HINDCOPPER, NATIONALUM, SILVERIETF, HDFCSILVER) | medium | Measured from data. "Sector-wide" is a fact; why the sector moved is not |
| **T3 Cue** | `LIKELY · silver` | overnight move of a mapped driver (curated `driver → symbols/sector` table × yfinance %) | "Likely: COMEX silver +3% overnight" | low–medium | **Inference.** Shown only when the driver moved more than a named threshold *and* the name is mapped to it |
| **T4 News** | — | — | — | — | Deferred (no free, licensed source) |
| **T5 LLM** | `model@v1` footnote | `local_llm` (qwen3-4b) | turns a T1 filing's `attchmntText` into a ≤40-character phrase | n/a | **Summariser only.** It never originates a reason. It may only rephrase a T0/T1/T1b row, and it is logged to `llm_reads.db`-style storage with `PROMPT_V`. With LM Studio down, the card falls back to `filing_headline()` |
| **None** | `NO REASON ON RECORD` | — | ZETWERK +6.2%, MEESHO +4.0%, ITCHOTELS +3.4%, PASHUPATI +3.1% | — | Shown as an explicit state, never left blank and never filled by a model |

**Why T5 must not originate reasons.** The reference card gives PASHUPATI "Yarn demand recovery". On
30-Nov the desk found no filing for PASHUPATI in the window. A plausible-sounding narrative with no source is
the failure that the desk's LLM rule already forbids ("a generated narrative … would be invention",
`local_llm.py`). The card footer should say: *"Reasons are filings, mechanics or sector clusters on record;
'Likely' rows are inferred; no reason is model-generated."*

**One-day coverage (30-Nov, n = 1 session; a snapshot, not a rate):**

| Universe | \|gap\| ≥ 2% | ex-date artefacts | material filing | any filing |
|---|---|---|---|---|
| ALL | 324 | 2 | 16 (5%) | 29 (9%) |
| EQ series | 226 | 2 | 15 (7%) | 25 (11%) |
| EQ & auction value ≥ ₹1 Cr | 15 | 1 | 3 (21%) | 4 (29%) |
| F&O | 4 | 1 | 1 of 3 | 2 of 3 |

The filter is what makes a card readable: 324 rows is a list, 15 is a card. The reference's "L/M ≥ 2%"
filter is not legible. It looks like \|gap\| ≥ 2% plus an MCap floor of about ₹1,000 Cr (the smallest row is
₹1,027 Cr). Suggested default: **EQ series, \|adjusted gap\| ≥ 2%, auction value ≥ ₹1 Cr or MCap ≥ ₹1,000 Cr,
non-band prints flagged** (all are named constants and untested priors).

## 4. Ontology impact-node design

There is no ontology to extend, so this is the first one. The design keeps it **small, closed-vocabulary
and dated**. It is SQLite with `tools/impact_graph.py`, not a graph database, and pre-open is its *first
writer*; `volume_anomaly` causes and B-184 policy events are candidates for later writers.

**Nodes**

| Node type | Key (de-dup identity) | Example | Lifetime |
|---|---|---|---|
| `driver` (**the impact node**) | `driver:<family>:<slug>` from a **closed vocabulary** | `driver:filing:order_win`, `driver:corp_action:bonus`, `driver:commodity:silver`, `driver:regulatory:usfda`, `driver:sector_cluster:metals` | permanent; reused across days |
| `event` (a dated instance of a driver) | `event:<ist_date>:<driver_key>:<source_ref or symbol>` | `event:2026-11-30:driver:filing:order_win:KEC#<filing_key>` | permanent ledger row |
| `symbol` | NSE symbol | `KEC` | permanent |
| `sector` | `sectors.py` canonical NSE-macro label (unmapped = no edge, never guessed) | `Capital Goods` | permanent |
| `theme` | curated slug, optional | `theme:precious_metals` | permanent |
| `gap_obs` | `(ist_trade_date, symbol)` | `2026-11-30 KEC +5.1%` | ledger |

**Edges**

| Edge | From → To | Attributes |
|---|---|---|
| `EXPLAINS` | event → gap_obs | `tier`, `confidence`, `derivation` (rule id / `model@vN`), `source_ref` |
| `INSTANCE_OF` | event → driver | — |
| `ABOUT` | event → symbol | — |
| `IN_SECTOR` | symbol → sector | `as_of` (from `sectors.lookup`) |
| `AFFECTS` | driver → sector / theme | `basis = curated` now; later `basis = measured`, with effect size and n from §8 |
| `PART_OF` | sector / driver → theme | curated |

**De-duplication across days**

- **Drivers never come from free text.** A reason maps into the closed `driver` vocabulary: filing `BUCKETS`,
  corporate-action subject → `bonus|split|dividend|rights|demerger`, commodity tickers, the `sectors.py` labels
  for clusters. Text that does not map goes to `driver:other:unmapped`, with the raw text kept as an attribute,
  and is counted. If the LLM is ever used for classification, its output must be one of the enum keys or it
  is rejected.
- **An event is unique per source.** A filing event is keyed on `filings_watch.filing_key` (already stable).
  The intimation and the signed copy collapse the same way `nse_filings_feed.material()` already does it, on
  `(symbol, bucket, category)`. Cluster and cue events are keyed `(ist_date, driver_key)`, so one silver day
  is one event with many `EXPLAINS` edges, not one per ETF.
- **Persistence across days is a query, not a merge.** "Silver driving gaps three days running" is
  `COUNT(DISTINCT ist_date)` of events on `driver:commodity:silver`. The driver node stays single and the
  events stay dated.
- **A "major" reason becomes a node by rule, not by a model:** any T0, T1 or T1b event; T2 when ≥ k names
  cluster; T3 only above the move threshold. Below the bar, the reason stays a row attribute and no event is
  written.

`AFFECTS` edges start as `curated` and are **unmeasured by label**, the same contract as `plan_odds_labels`.
They become `measured` only through a pre-registered study (§8).

## 5. Placement: Home "What moved today" (recommended) vs Market Sentiment

| | **Home → What moved today** | Market Sentiment |
|---|---|---|
| Question it answers | "why did *this name* move?": the same question as the cause-attributed volume spikes already there | "how does the *tape* feel?": an index-level 0–100 gauge |
| Shared vocabulary | `volume_anomaly` cause taxonomy, filings, the "attention list, not signal" caption | none; it is per-index and carries the B-66 null warning |
| When the user looks | The machine is US Eastern, so the auction runs 22:30–22:38 EST (23:30–23:38 EDT) the evening before. The card will mostly be read **the next morning ET, after the IST session**, on Home first | a regime check, opened on demand |
| Load rule | reads the stored snapshot, so no fetch on load (Home's rule holds) | same |
| Monolith cost | one tab label in `render_trending_stocks` and one call into `desk_pages/pre_open_gaps.py`: **≤ 2 lines** (ratchet `MAX_LINES 11,650`, actual 11,630) | similar |

**Recommendation: Home, as a "Pre-open gaps" lens** in the existing *What moved today* tabs. Market Sentiment
gets at most **one gap-breadth tile** later ("Auction: 14 up / 183 down — gap-down breadth", from the payload's
`advances`/`declines`). That is a tape description and fits there. Per-symbol reasons do not.

Because the card is mostly read after the session, it should also show **how the gap fared** once the day's
bhavcopy exists: open, close vs IEP, gap filled yes/no. A reason on its own is a claim; a reason next to its
outcome is a record.

**Mockup (card, not a table: one bordered container, grouped rows, provenance badges).**
Desk card style: the scanner-results-as-cards rule holds, and this is a single report card like the
Scanner Hub share cards, with copy-as-text and copy-as-image.

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Pre-Open Gaps · Mon 30-Nov-2026 · auction FINAL 09:08:16 IST   ● stored  │
│ EQ · |adj gap| ≥ 2% · auction ≥ ₹1 Cr · 15 of 2,348 · 2 ex-date adjusted │
├──────────────────────────────────────────────────────────────────────────┤
│ ▲ GAPPING UP (11)                                       Gap   Auction  Day│
│ ZETWERK   — no reason on record —                       +6.2%  ₹2.5Cr  …  │
│ KEC       [FILED·ORDER_WIN] Bagging of orders ↗pdf       +5.1%  ₹3.2Cr  …  │
│ E2E       [FILED·ORDER_WIN] Order received ↗pdf          +4.1%  ₹1.8Cr  …  │
│ APLAPOLLO [FILED·M&A] … ↗pdf                             +3.0% ₹54.3Cr  …  │
│ …                                                                        │
│ ▼ GAPPING DOWN (n)                                                       │
│ …                                                                        │
│ ⓘ TECHM  [EX-DATE] Bonus 1:1 — raw −49.8% → adjusted +0.4% (hidden)      │
│ ⓘ INTERARCH [EX-DATE] Split ₹10→₹2 — raw −79.7% → adjusted +1.4%        │
├──────────────────────────────────────────────────────────────────────────┤
│ 15 gaps · 3 filed · 0 cluster · 0 likely · 12 no reason on record        │
│ Reasons are filings / mechanics / sector clusters on record. "Likely" =  │
│ inferred. No reason is model-generated. Attention list, not a signal.    │
└──────────────────────────────────────────────────────────────────────────┘
```

Before 09:08 IST, the header reads **"INDICATIVE · auction not settled · 09:05:41 IST"** in the accent colour,
with provisional rows (the parked plan's `provisional=1`). After the close, the **Day** column fills from the
bhavcopy. On a non-trading day the header reads **"Session of 27-Nov"** (trade date taken from the feed's
`lastUpdateTime`, never from the clock). Each symbol keeps the desk's deep links: PA, SA and chart.

## 6. Timing (US Eastern machine vs IST)

- IST is EST + 10:30 in winter and EDT + 9:30 in summer, so the auction moves **one local hour across US DST**:
  22:30–22:38 EST, or 23:30–23:38 EDT, **on the previous local evening**. The IST trading day Mon–Fri falls on
  **Sun–Thu evenings** locally.
- **The parked plan's job times are written in IST but would run in local time.** Its `preopen_capture` at
  "09:10" would fire at 09:10 ET, which is 19:40/18:40 IST, after the close. That only works because the snapshot
  persists. Its `in_auto_window` must use `ZoneInfo("Asia/Kolkata")`, as the desk's PRE-OPEN state already does.
- **Recommended jobs:**
  1. **`preopen_capture`, daily at 07:00 local.** That is 17:30 IST (EST) or 16:30 IST (EDT): after the close,
     on the same calendar weekday as the IST session, which is the `dma_watch` precedent. In one run it captures
     the final auction, applies T0 corporate actions, attaches T1/T1b/T2/T3 reasons, and fills the day outcome
     from the bhavcopy. It is DST-proof and needs no IST gating.
  2. *Optional* `preopen_live`, an interval job every 2 minutes from 22:00 to 00:15 local, every day, gated in
     the script to 09:00–09:14 IST Mon–Fri. Build it only if the user actually watches the auction live (Q1).
     It writes provisional rows; the 07:00 run writes the final ones.
- **The filings window must be computed in IST.** `nse_filings_feed.fetch()` defaults `today=date.today()`,
  which is the *local* date: at 22:35 ET that is the previous IST day, and it would miss every filing made
  between 00:00 and 09:08 IST. Pass `today` = the IST trade date and `days` back to the previous session
  (weekends and holidays included).

## 7. Persistence and retention

- **Yes, keep a ledger.** NSE serves only the latest auction, so a missed day **cannot be re-fetched**. That makes
  it category **(b), frozen input**, like `cache:svp_bars/`, not category (a).
- Tables:
  - `tools/preopen.db`:
    - `auction_snapshots`: the parked plan's Task 2 table, plus `adj_factor`, `adj_gap_pct` and `ca_subject`.
    - `gap_reasons`: one row per (trade_date, symbol, tier, source_ref), holding text, derivation and confidence.
    - `gap_outcomes`: day-level, from the bhavcopy.
  - `tools/impact_graph.db`: `nodes`, `events`, `edges`.
- **Retention**: add a rule before the first write, or `test_retention`'s coverage test fails:
  ```python
  Rule("b-preopen", "b", "keep", ("db:preopen.db:*", "db:impact_graph.db:*"),
       note="NSE serves only the latest auction; a missed day is unrecoverable"),
  ```
  (Or append both to `b-ledgers`.) Both `.db` files are picked up by the existing `tools/*.db` backup job.
  Size is small: about 2,350 rows a day for ALL, about 600k rows a year.
- If the optional T5 LLM phrasing is used, it goes through `local_llm`, whose cache is already covered by the
  `a-llm` rule.

## 8. Can gap-plus-reason outcomes be measured? Yes, and partly *now*

- **Day-level outcomes need no 5-minute bars.** The bhavcopy gives open/high/low/close, so `gap_filled`,
  `close_vs_open` and `held = sign(gap)·(close − prev_close_adj) > 0` are free, archived, and not subject to
  Yahoo's 60-day intraday limit.
- **A backfill is possible without the pre-open feed.** For names where the auction traded, the bhavcopy
  **OPEN** is the auction's equilibrium price, so historical gaps ≈ open / adjusted prev close. The filings
  stream takes date ranges. A retrospective study could therefore run before any UI is built. *To verify:* how
  far back the announcements endpoint goes.
- **Pre-registration sketch (B-number at plan time):**
  - **H0:** among liquid EQ names with \|adj gap\| ≥ 2%, the rate at which the gap holds to the close is the same
    for T1-filed gaps and for no-reason gaps.
  - **Secondary:** by filing bucket (ORDER_WIN vs RESULTS vs GOVERNANCE), and T2-cluster vs isolated.
  - Use the same-day cross-section as the baseline, with a planted-effect control (the `movers_edge` convention).
  - The 30-Nov snapshot suggests about 3 filed gaps a day among liquid names, so a few hundred sessions are
    needed. That argues for the backfill.
- A null is a result. It would tell the user that "filed" is context, not a reason to act, which is still what
  the card says.

## 9. Phased build plan (after approval)

| Phase | Scope | Effort |
|---|---|---|
| **0 Spikes** | Probe that the snapshot persists until the next 09:00 IST. Probe how deep the announcements history goes. Write a corporate-actions fetcher (`nse_corp_actions.py`) and adjustment factors (bonus a:b, split, rights ignored with a flag) | 0.5 d |
| **1 Capture + store** | Parked-plan Tasks 1–3, with T0 adjustment, MCap for displayed rows, and T/O avg from the bhavcopy. 07:00 local job. `retention.RULES` entry | 1.5 d |
| **2 Reasons T0–T2** | `preopen_reasons.py`: strict IST window, T1 match through `nse_filings_feed.material`, T1b deals, T2 sector cluster. Pure functions with fixtures (TECHM/INTERARCH/KEC from 30-Nov) | 1.5 d |
| **3 Card on Home** | `desk_pages/pre_open_gaps.py` as a lens in *What moved today*. Grouped card, tier badges, the INDICATIVE / FINAL / Session-of states, the day-outcome column, copy-as-text/image. ≤ 2 lines in `dashboard_app`. Fresh :8502 browser check | 1 d |
| **4 Impact graph** | `impact_graph.py` + db: closed driver vocabulary, writers for T0–T2 events, a "driver history" mini-view (e.g. "silver: 3 sessions this week"). Optional: let `volume_anomaly` write too | 1.5–2 d |
| **5 T3 cues + T5 phrasing** (optional) | Curated `driver → symbols/sector` table, extra yfinance rows (SI=F, HG=F, ALI=F), "Likely:" rows. LLM ≤40-character rephrase of T1 text, logged with `PROMPT_V` | 1 d |
| **6 Study** | Pre-registered held-vs-reason study on the backfill. Wiki result and `claims_lint` | 1–1.5 d |
| | **Total** | **≈ 8–9 days**; Phases 0–3 alone give a working honest card in ≈ 4.5 d |

The parked plan's phases 2–3 (5-minute outcomes, setup score) stay parked. This card does not need them.

## 10. Open questions for the user

1. **Do you watch the auction live** (about 22:30 ET), or read it the next morning? That decides whether the
   optional `preopen_live` job and the INDICATIVE state are worth building.
2. **Universe and filter:** start with liquid EQ names and \|gap\| ≥ 2% (about 15 a day on 30-Nov), or match the
   reference's apparent MCap ≥ ₹1,000 Cr floor? Should F&O-only be a toggle?
3. **The ontology scope:** should it be a desk-wide `impact_graph` that volume spikes and policy events also
   write into, or should it stay pre-open-only to begin with?
4. **T3 "Likely" cues:** should they appear at all, given they are inference? Or should the card show only
   T0–T2 plus "no reason on record"?
5. **The LLM:** should it rephrase filing text, or should `filing_headline()` be used as is? The model never
   writes reasons in either case.
6. **Run the backfill study (§8) before building the card, or after?**

## Evidence For

- Every needed feed is free and already reachable through the desk's NSE session. The parked plan, the filings
  stream, the cause taxonomy and the LLM door all exist.
- The live probe shows the reason pipeline can be honest about provenance at low cost.

## Evidence Against

- Coverage by facts is thin: on one session, 5–29% of gappers had a filing, depending on the universe. Most rows
  will say "no reason on record". That is honest, but it is less satisfying than the reference card.
- n = 1 session. The coverage figures are a snapshot, not rates.
- Without the T0 gate, the card's biggest movers are artefacts, and the reference card does not appear to have
  this gate ("Post split correction" as a *reason*).

## Conclusion

Build it, in the honest form: Home lens, T0–T2 reasons with badges, an explicit no-reason state, a small
closed-vocabulary impact graph, a ledger with retention class (b), and a 07:00 ET job. Measure reason vs hold
through the bhavcopy backfill before giving any reason tier more weight than "context".

## Action Taken / Plan

- Nothing built and nothing committed. The plan in §9 waits for the user's approval and their answers to §10.
- **2026-11-29: the user approved Phases 0–3.** The plan is `docs/superpowers/plans/2026-11-29-pre-open-gap-reasons.md`.
  It supersedes Tasks 1–3 of the parked 2026-10-22 plan. It moves the job to **10:00 local** rather than 07:00,
  so that the bhavcopy (and with it the day outcome) is out when the job runs. MCap is shown only from the F&O
  feed. Open questions Q1–Q6 were taken at their defaults and are listed in the plan header.

## Outcome (fill in later)

**Phase-0 probes (2026-11-29 23:48 EST = 30-Nov 10:18 IST):**
- **Snapshot persistence.** At 10:18 IST the endpoint still served `30-Nov-2026 09:08:24`. Whether it holds through the evening (the job runs 19:30–20:30 IST) is checked by the first scheduled run. The job takes its trade date from the feed, so a wrong-day snapshot cannot be mis-filed.
- **Deals history.** `/api/historical/bulk-deals` returns HTML, so it is not usable. `/api/historicalOR/bulk-block-short-deals?optionType=bulk_deals|block_deals&from=&to=` returns JSON by date: 70 bulk and 11 block deals for 27-Nov, with fields `BD_DT_DATE, BD_SYMBOL, BD_CLIENT_NAME, BD_BUY_SELL, BD_QTY_TRD, BD_TP_WATP`. **T1b is enabled**, reading the previous session's deals.
- **Announcements depth.** The date-ranged stream returns 2,772 rows for 9–15 Jan 2024 and 728 for 8–10 Mar 2021, so a multi-year §8 backfill is feasible.
**Phases 0–3 built, 2026-11-30 (B-209).** The card is on Home → What moved today, and `preopen_daily` runs at 10:00 ET.
- First live run: 2,348 rows, 14 on the card. Primary reasons were T1 3, T2 1, NONE 10 (71% no reason on record), against the 29% "any filing" seen for liquid names in §3.
- The ex-date gate worked on real data: TECHM and INTERARCH were moved out of the ranking into notes.
- Still pending:
  - Phase 4: the impact graph (ontology).
  - Phase 5: T3 "Likely" cues and T5 LLM phrasing.
  - Phase 6: the pre-registered study.
  - Coverage rates after 20+ captured sessions.
  - Whether the snapshot is still served at 10:00 ET. The first scheduled run answers this.

## Related Pages

- [[analyses/Open-Backlog]]: where the B-number for this work would be filed.
- [[analyses/Intraday-Store]]: the 5-minute-bar store and its 60-day Yahoo limit, which this design avoids.
- [[analyses/Policy-Event-Study-Result]]: the nearest existing event store, and the measured-before-labelled precedent.
- [[analyses/Daily-Pipeline-Morning-Report-Roadmap]]: the morning report this card could feed.

## Sources

- Reference image shared by the user (third-party "Pre-Open Gaps Analysis" card, 27-Nov-2026 09:09:54 IST).
- Live NSE probes on 30-Nov-2026 09:58 IST: pre-open FO/ALL, corporate actions and filings stream. The scripts
  were kept in the session scratchpad and are not part of the repo.

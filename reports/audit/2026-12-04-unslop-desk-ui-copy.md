# Unslop audit: desk UI copy

**Date:** 2026-12-04
**Scope:** every user-facing string in the 44 Streamlit files under `tools/`. This covers `dashboard_app.py`, `sbc_app.py`, all of `tools/desk_pages/` and the shared panels.
**Method:** I parsed each file's syntax tree (AST) and pulled the string literals passed to `st.*` display calls. That gave 1,521 strings. After dropping inline CSS and HTML wrappers, 1,442 were prose. I scanned those for word-level, rhythm-level and structure-level AI-prose patterns. Then I read the 37 longest captions and every flagged contrast line by hand.
**Not run:** the unslop plugin itself. It isn't enabled on this account, so this audit uses its three levels (word, rhythm, structure) with my own pattern set. Strings built inside helper functions or assembled from variables aren't captured.

## Verdict

**Word level: clean.** The desk has no hype vocabulary. None of these appear: *seamless, robust, powerful, delve, leverage* (except as the finance term), *insights, journey, crucial, effortless, comprehensive*. There are no sparkle emoji and no chatty openers ("Let's…", "Welcome to…"). The writing is specific and numerate, and it says what was and wasn't measured. That is the opposite of slop.

**Structure and rhythm: this is where the AI fingerprint shows.** Five habits recur often enough to read as machine-written, even though every individual sentence is accurate.

## Findings (most visible first)

### 1. The "X, not Y" aphorism is a house tic (28 strings)

The disclaimer itself is policy and should stay. The desk is a research desk, and saying a list is unmeasured is calibration, not failure. The problem is that the disclaimer gets coined fresh each time as a punchy contrast, and these lines often stack two or three in one caption:

- "Context, not a signal." appears 6 times verbatim. Variants include: "A view, not a signal", "An attention list, not a signal", "Description, not a signal", "A NEWS FEED, not a signal", "a reading list, not an edge claim", "a discovery lens, not an edge… Coverage, not edge."
- `dashboard_app.py:6440` ends a single caption with "not by evidence", then "a filter, not a bonus", then "a shortlist to research, not a buy list".
- `dashboard_app.py:3980/3997`: "Where money went, not where it will go — a reading order, not a buy list." That's two contrasts in one line.
- Epigram closers: "volume is a veto, not a vote" (10900), "That is a reading, not an absence of one." (3987), "this is a failed read, not a quiet day" (`nse_filings_feed.py:230`), "Read the shape, not the area." (2465).

**Fix:** replace the prose disclaimer with one consistent status chip rendered by a shared helper, such as `UNMEASURED`, `MEASURED · null` or `MEASURED · edge`. Captions then only say what the panel shows. The policy gets stronger, because it becomes uniform and scannable, and the tic goes away.

### 2. Em dash as the default joint (287 strings, 19%)

One prose string in five uses an em dash, and 22 use two or more. Most are mid-sentence pivots that a period, colon or parentheses would carry better. Examples include `breadth_strip.py:593` (three dashes chaining clauses) and `high_growth_screener.py:17` (a dash inside a parenthetical inside a dashed clause).

**Fix:** allow at most one dash per caption. Use a colon before an explanation and a full stop before a new claim.

### 3. Emphasis inflation: bold, CAPS and italic all at once (47 strings with ≥2 bold spans; 45 with CAPS emphasis words)

When everything is bold, nothing is.
- `svp_structure.py:232` has 8 bold spans plus "SECOND", "NOT", "MEASURED", "INVERTED", "NOT shipped". It reads like it's shouting.
- CAPS for stress: "SHAPE" (2273), "STRENGTH" / "POSITION" (`stock_panels.py:446`), "ABOVE" (6093), "IS high volume" (10108).

**Fix:** use one bold span per caption, for the single thing a reader must not miss. Drop CAPS for emphasis, but keep it for status values like STRONG, BUY and FAILED.

### 4. Changelog voice leaking into the product (12 strings with bead/PR IDs, 15 with source filenames, 37 captions over 350 chars)

The captions narrate how the panel came to be, not what the reader is looking at:
- Bead IDs in the UI: "B-34r2… B-34r4" (4666), "B-172… Kept by owner decision (B-172r)" (6440), "PR-1c" (`fundamental_panel.py:273`).
- Source files and internals: "`backtest._simulate_plan` walks entry → stop/target bar by bar" (`scanner_plans.py:269`), "`svp_structure_signal.js`" (`svp_structure.py:232`), "`py -3 -c \"import lxml\"`" in a user warning (4196).
- Build-log phrasing: "both confirmed working via reverse-engineered public APIs", "**Corporate filings are now wired up**" (10108). "The pre-registration fixed that consequence before the run" (`svp_structure.py:232`).
- Length: `svp_structure.py:232` runs to about 1,000 characters, and `stock_panels.py:446` runs to about 800.

**Fix:** keep provenance, since the stale-claims lint depends on it, but move it one click down. Use a one-line caption, plus a "How this was measured" expander that holds the bead ID, numbers and file references.

### 5. Defensive self-justification (14 strings)

"actually printed… actually earned" (2553), "actually measured… actually sits" (2447), "on purpose" (9208, 11084, `svp_structure.py:232`), "genuinely" (4196, 10914), "honest to report" (11084). Each one answers a reviewer who isn't in the room. The numbers already carry the weight, and the adverb weakens them.

**Fix:** delete the adverb, so "at a rate this company has printed".

## Content issues found along the way (not slop, but higher priority)

- **Expired prediction still live.** `desk_pages/astro_timing.py:272` shows "**Nov 2026** · **Prediction** · **Major crash predicted**", and line 491 draws "Red flag: Nov 2026 full crash signal". November 2026 is over. The SBC crash signatures also failed out-of-sample, per the SBC tool notes. The row needs to be dated as a past call and resolved, or removed.
- **Trading-desk routine on an investment desk.** `dashboard_app.py:3911` has a timetable ("8:30 AM… 9:15 – 3:30 PM Execute confirmed breakouts; manage stops/targets"). It conflicts with the research-desk framing used everywhere else. It also has no timezone, though the machine runs on US Eastern and NSE runs on IST.

## Suggested order

1. Fix the expired November 2026 prediction (content, 5 min).
2. Add a shared status-chip helper and replace the 28 contrast disclaimers (1 session; the largest visible win).
3. Move bead IDs and internals into "How this was measured" expanders in the 10 longest captions.
4. Run a dash, bold and adverb sweep page by page while each page is being touched anyway, for example during the B-87r extraction.

## Reproduce

These are scratch scripts outside the repo: `extract_copy.py` (the AST extractor) and `scan_slop.py` (the pattern scan). Run them with `py -3.14`, because `home_layout.py` uses 3.12+ f-string syntax.

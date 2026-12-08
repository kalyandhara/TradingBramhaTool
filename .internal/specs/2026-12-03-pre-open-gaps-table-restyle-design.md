# Pre-Open Gaps table restyle — design (2026-12-03, bead Trading_Bramha-bk8)

Approved by the user in brainstorming. Render-only change in `tools/desk_pages/pre_open_gaps.py`;
`card_model` / `card_text` (Copy) untouched, meaning and disclaimer unchanged.

- **One HTML table** (`table_html`) instead of per-row `st.columns`; CSS in its own
  `st.markdown` (`table_css`) because the desk's global CSS hides any markdown
  container that holds a `<style>`.
- **Compact rows** (~30px), reason on one line with ellipsis + full text in a `title` tooltip.
- **Columns:** Symbol · sparkline (column present only when some row has stored closes) ·
  Gap · Reason (flex) · Auction ₹Cr · T/O avg ₹Cr · MCap ₹Cr · Day.
- **Reason pills:** small outlined uppercase pills, tier colours (EX-DATE accent, FILED good,
  DEAL info, CLUSTER #6d28d9); "no reason on record" → dashed grey "— none on record".
- **Gap:** tinted chip (good/risk soft) + 2px bar scaled to the card's max |gap|.
- **Numbers:** right-aligned mono tabular, muted; missing → faint "—".
- **Groups:** tinted divider rows inside one table (▲ up green, ▼ down red, ⓘ ex-date amber,
  ex-date only when non-empty); empty up/down group → "None" row.
- **Safety:** company text via `html_escape` (HTML + markdown/directive chars → entities);
  URLs via `safe_url`. Sparkline is an inline SVG from `watch_rail.read_sparks` (the old
  path passed raw closes to `st.image`).
- **Hover chart (follow-up):** `components/gap_hover.js`, installed once into the page by
  `hover_bridge()` (zero-height component), opens the B-180 daily candle card (130 bars,
  volume, SMA20/50, + pre-open gap) on resting over a symbol; `data-chart` carries the `.NS` ticker.
- **Chart tool (follow-up):** 📈 after each symbol → `ui_tables.chart_url` (:5001) in the one
  reused `tb_chart_tool` popup window, as the watch_rail tables.

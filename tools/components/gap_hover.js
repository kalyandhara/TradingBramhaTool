// Pre-Open Gaps hover chart — the B-180 card (components/watch_rail) for the
// gaps table, which is static markdown HTML and so cannot run script itself.
// desk_pages/pre_open_gaps.hover_bridge() injects this file ONCE into the
// Streamlit page (the parent realm, so it survives reruns that rebuild the
// table) and refreshes window.__tbGapHoverCfg on every run. Rest on a symbol
// in `table.pog` for OPEN_MS → a daily candle card (130 bars, volume, SMA20/50)
// from the :5001 chart server. Same library tag (#tb-lwc) as the rail.
(function () {
  if (window.__tbGapHoverInstalled) return;
  window.__tbGapHoverInstalled = true;

  const LWC_SRC = "https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js";
  const OPEN_MS = 250, CLOSE_MS = 200, FETCH_MS = 6000, ERR_TTL_MS = 60000;
  const CARD_W = 560, CARD_H = 340;
  if (window.matchMedia("(hover: none)").matches) return;   // touch: the link just opens Analyze

  const D = document;
  let card = null, chart = null, openTimer = null, closeTimer = null, token = 0, openFor = null;
  const cache = new Map();
  const cfg = () => window.__tbGapHoverCfg || {};
  const cardW = () => Math.min(CARD_W, window.innerWidth - 16);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  function loadLwc() {
    if (window.LightweightCharts) return Promise.resolve(window.LightweightCharts);
    let s = D.getElementById("tb-lwc");
    if (s && s.dataset.state === "failed") { s.remove(); s = null; }
    if (s && !s.dataset.state && !s.dataset.pending) { s.remove(); s = null; }
    if (!s) {
      s = D.createElement("script");
      s.id = "tb-lwc"; s.src = LWC_SRC; s.dataset.pending = "1";
      s.addEventListener("load", () => { s.dataset.state = "ok"; delete s.dataset.pending; }, {once: true});
      s.addEventListener("error", () => { s.dataset.state = "failed"; delete s.dataset.pending; }, {once: true});
      D.head.appendChild(s);
    }
    const tag = s;
    return new Promise((ok, bad) => {
      const done = () => window.LightweightCharts ? ok(window.LightweightCharts)
                                                  : bad(new Error("chart library failed to load"));
      if (tag.dataset.state) return done();
      const timer = setTimeout(() => { tag.dataset.state = "failed"; delete tag.dataset.pending;
                                       bad(new Error("chart library timed out")); }, FETCH_MS);
      tag.addEventListener("load", () => { clearTimeout(timer); done(); }, {once: true});
      tag.addEventListener("error", () => { clearTimeout(timer); done(); }, {once: true});
    });
  }

  function ensureCard() {
    if (card && card.isConnected) return card;
    const t = cfg().theme || {};
    card = D.createElement("div");
    card.id = "tb-gap-hover-card";
    Object.assign(card.style, {
      position: "fixed", zIndex: "10000", display: "none",
      width: cardW() + "px", height: CARD_H + "px", boxSizing: "border-box",
      background: t.surface || "#fff", color: t.text || "#111",
      border: `1px solid ${t.border || "#ddd"}`, borderRadius: "10px",
      boxShadow: "0 12px 32px rgba(0,0,0,0.18)", padding: "8px 10px", fontSize: "12px",
      fontFamily: "'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif",
    });
    card.innerHTML = `<div class="tb-hc-head" style="display:flex;gap:10px;align-items:baseline;` +
      `white-space:nowrap;overflow:hidden;margin-bottom:4px"></div>` +
      `<div class="tb-hc-body" style="position:relative;height:${CARD_H - 44}px"></div>`;
    card.addEventListener("mouseenter", () => clearTimeout(closeTimer));
    card.addEventListener("mouseleave", scheduleClose);
    D.body.appendChild(card);
    return card;
  }

  function hideCard() {
    clearTimeout(openTimer); clearTimeout(closeTimer);
    token++; openFor = null;
    if (chart) { try { chart.remove(); } catch (e) {} chart = null; }
    if (card) card.style.display = "none";
  }
  function scheduleClose() { clearTimeout(closeTimer); closeTimer = setTimeout(hideCard, CLOSE_MS); }

  // Beside the Symbol cell, over the Reason column; flips up near the bottom.
  function place(cell) {
    const rr = cell.getBoundingClientRect();
    const vw = window.innerWidth, vh = window.innerHeight, w = cardW();
    card.style.width = w + "px";
    let left = rr.right + 8;
    if (left + w > vw - 8) left = Math.max(8, vw - w - 8);
    let top = rr.top - 8;
    if (top + CARD_H > vh - 8) top = rr.bottom - CARD_H + 8;
    top = Math.max(8, Math.min(top, vh - CARD_H - 8));
    card.style.left = left + "px"; card.style.top = top + "px";
  }

  const setHead = html => { card.querySelector(".tb-hc-head").innerHTML = html; };
  function setBody(text) {
    const b = card.querySelector(".tb-hc-body");
    b.innerHTML = text ? `<div style="padding:40px 0;text-align:center;color:` +
      `${(cfg().theme || {}).muted || "#888"}">${esc(text)}</div>` : "";
    return b;
  }

  async function fetchBars(sym) {
    const hit = cache.get(sym);
    if (hit && hit.bars) return hit;
    if (hit && hit.err && Date.now() - hit.at < ERR_TTL_MS) throw new Error("unavailable");
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), FETCH_MS);
    try {
      const res = await fetch(`${cfg().chart_api}?symbol=${encodeURIComponent(sym)}&timeframe=1d&bars=130`,
                              {signal: ctl.signal});
      const data = await res.json();
      if (!res.ok || data.error || !Array.isArray(data.bars) || data.bars.length < 5) throw new Error("unavailable");
      const out = {bars: data.bars};
      cache.set(sym, out);
      return out;
    } catch (e) {
      cache.set(sym, {err: true, at: Date.now()});
      throw e;
    } finally {
      clearTimeout(t);
    }
  }

  function sma(bars, n) {
    const out = []; let sum = 0;
    for (let i = 0; i < bars.length; i++) {
      sum += bars[i].close;
      if (i >= n) sum -= bars[i - n].close;
      if (i >= n - 1) out.push({time: bars[i].time, value: sum / n});
    }
    return out;
  }

  async function openCard(cell) {
    const a = cell.querySelector("a.sym");
    const sym = a.textContent.trim(), chartSym = a.dataset.chart;
    const c = cfg(), t = c.theme || {};
    const my = ++token;
    openFor = sym;
    ensureCard();
    if (chart) { try { chart.remove(); } catch (e) {} chart = null; }
    const analyze = `<a href="${esc(c.analyze_base + encodeURIComponent(sym))}" target="_blank" ` +
      `rel="noopener" style="margin-left:auto;color:${t.link || "#2563eb"};text-decoration:none">Analyze ↗</a>`;
    const gap = a.dataset.gap ? `<span style="color:${t.muted}">Pre-open gap ${esc(a.dataset.gap)}</span>` : "";
    setHead(`<b>${esc(sym)}</b><span style="color:${t.muted}">Daily</span>${gap}${analyze}`);
    setBody("Loading…");
    place(cell);
    card.style.display = "block";
    let got, L;
    try {
      [got, L] = await Promise.all([fetchBars(chartSym), loadLwc()]);
    } catch (e) {
      if (my === token) setBody("Chart unavailable");
      return;
    }
    if (my !== token) return;
    const bars = got.bars, last = bars[bars.length - 1], prev = bars[bars.length - 2];
    const chg = prev && prev.close ? (last.close - prev.close) / prev.close * 100 : null;
    const cc = chg == null || chg === 0 ? t.muted : (chg > 0 ? c.good : c.risk);
    const f = v => Number(v).toFixed(2);
    setHead(`<b>${esc(sym)}</b><span style="color:${t.muted}">Daily</span>` +
      `<span>O ${f(last.open)} H ${f(last.high)} L ${f(last.low)} C ${f(last.close)}</span>` +
      `<span style="color:${cc}">${chg == null ? "" : (chg > 0 ? "+" : "") + chg.toFixed(2) + "%"}</span>` +
      gap + analyze);
    const body = setBody("");
    try {
      chart = L.createChart(body, {
        width: cardW() - 22, height: CARD_H - 44,
        layout: {background: {color: t.surface || "#fff"}, textColor: t.muted || "#666", fontSize: 11},
        grid: {vertLines: {color: t.grid || "#eee"}, horzLines: {color: t.grid || "#eee"}},
        rightPriceScale: {borderColor: t.border || "#ddd"},
        timeScale: {borderColor: t.border || "#ddd"},
        crosshair: {mode: 0},
      });
      const candles = chart.addCandlestickSeries({
        upColor: c.good, downColor: c.risk, borderVisible: false, wickUpColor: c.good, wickDownColor: c.risk,
      });
      candles.priceScale().applyOptions({scaleMargins: {top: 0.06, bottom: 0.24}});
      candles.setData(bars.map(b => ({time: b.time, open: b.open, high: b.high, low: b.low, close: b.close})));
      const vol = chart.addHistogramSeries({priceFormat: {type: "volume"}, priceScaleId: "vol"});
      chart.priceScale("vol").applyOptions({scaleMargins: {top: 0.8, bottom: 0}});
      vol.setData(bars.map(b => ({time: b.time, value: b.volume,
        color: (b.close >= b.open ? c.good : c.risk) + "66"})));
      chart.addLineSeries({color: t.sma20 || "#2563eb", lineWidth: 1, priceLineVisible: false,
                           lastValueVisible: false}).setData(sma(bars, 20));
      chart.addLineSeries({color: t.sma50 || "#a14a0b", lineWidth: 1, priceLineVisible: false,
                           lastValueVisible: false}).setData(sma(bars, 50));
      chart.timeScale().fitContent();
    } catch (e) {
      setBody("Chart unavailable");
    }
  }

  // Delegated on the document: the table is rebuilt on every Streamlit rerun.
  const symCell = el => el && el.closest && el.closest("table.pog td.symcell");
  D.addEventListener("mouseover", e => {
    const cell = symCell(e.target);
    if (!cell || !cell.querySelector("a.sym[data-chart]") || e.target.closest("a.chartbtn")) return;
    clearTimeout(closeTimer);
    const sym = cell.querySelector("a.sym").textContent.trim();
    if (openFor === sym && card && card.style.display === "block") return;
    clearTimeout(openTimer);
    openTimer = setTimeout(() => openCard(cell), OPEN_MS);
  });
  D.addEventListener("mouseout", e => {
    const cell = symCell(e.target);
    if (!cell || (e.relatedTarget && cell.contains(e.relatedTarget))) return;
    clearTimeout(openTimer);
    scheduleClose();
  });
  window.addEventListener("scroll", hideCard, true);
  D.addEventListener("keydown", e => { if (e.key === "Escape") hideCard(); });

  // 📈: the chart tool in ONE named, sized window (as the watch_rail tables),
  // so stepping down the list does not pile up windows.
  D.addEventListener("click", e => {
    const btn = e.target.closest && e.target.closest("table.pog a.chartbtn");
    if (!btn) return;
    e.preventDefault();
    hideCard();
    const w = window.open(btn.href, "tb_chart_tool", "popup,width=1400,height=900");
    if (w) w.focus();
  });
})();

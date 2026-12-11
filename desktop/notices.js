// Bramha Charts (Windows app): the About box, shown by itself on the first run,
// and the "newer version" notice. Added to the page by notices.py.
(async () => {
  const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids);
    return e;
  };
  const link = (text, href) => el('a', { href, textContent: text, target: '_blank', rel: 'noopener' });
  const save = change => fetch('/desktop/state', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(change),
  }).catch(() => {});

  let state;
  try { state = await (await fetch('/desktop/state')).json(); } catch { return; }

  document.head.append(el('style', { textContent: `
    #app-about { margin: auto; max-width: 460px; padding: 22px 24px; border: 1px solid var(--border); border-radius: 10px;
      background: var(--bg-header); color: var(--text-primary); font: 14px/1.55 system-ui, sans-serif; }
    #app-about::backdrop { background: rgba(0,0,0,.55); }
    #app-about h2 { margin: 0 0 10px; font-size: 18px; }
    #app-about ul { margin: 0 0 12px; padding-left: 20px; }
    #app-about li { margin-bottom: 7px; }
    #app-about a, #app-update a { color: var(--accent); }
    #app-about label { display: flex; gap: 8px; align-items: center; margin-bottom: 12px; }
    #app-about small { display: block; color: var(--text-secondary); margin-bottom: 16px; }
    .app-btn { font: 600 13px system-ui, sans-serif; padding: 6px 14px; border-radius: 6px; cursor: pointer;
      border: 1px solid var(--border); background: var(--bg-input-alt); color: var(--text-primary); }
    #app-update { display: flex; gap: 10px; align-items: center; font-size: 13px; color: var(--text-primary); }
  ` }));

  const ok = el('button', { className: 'app-btn', textContent: 'OK', autofocus: true });
  const box = el('dialog', { id: 'app-about' },
    el('h2', { textContent: 'Bramha Charts' }),
    el('ul', {},
      el('li', { textContent: 'Stock prices come from Yahoo Finance, crypto from Hyperliquid, and company filings and option data from NSE and BSE. Your PC gets them directly, over your own internet connection.' }),
      el('li', { textContent: 'Prices can be late or wrong. Stocks refresh about every 30 seconds and are not live exchange prices. Check with your broker before you act.' }),
      el('li', { textContent: 'This is a research tool, not financial advice. Patterns and signals are often wrong.' }),
      el('li', { textContent: 'Your drawings and settings stay on this PC.' })));
  box.setAttribute('aria-label', 'About Bramha Charts');
  if (state.can_update) {
    const tick = el('input', { type: 'checkbox', checked: state.updates });
    tick.onchange = () => { save({ updates: tick.checked }); if (!tick.checked) document.getElementById('app-update')?.remove(); };
    box.append(el('label', {}, tick, 'Check for a new version once a day'));
  }
  box.append(
    el('small', {}, `Version ${state.version}. Charts by `, link('TradingView Lightweight Charts', 'https://www.tradingview.com/'),
      '. This app is not connected to TradingView or any exchange.'),
    ok);
  ok.onclick = () => { box.close(); save({ seen: true }); };
  document.body.append(box);

  const bar = document.getElementById('ws-indicator').parentElement;
  const about = el('button', { className: 'app-btn', textContent: 'About' });
  about.onclick = () => box.showModal();
  bar.append(about);
  if (state.latest) {
    bar.prepend(el('div', { id: 'app-update' }, `Version ${state.latest} is out`, link('Download', state.page)));
  }
  if (!state.seen) box.showModal();
})();

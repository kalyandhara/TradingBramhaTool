# Bramha Charts for Windows: design

Status: approved by the owner, 2026-12-10. Size: a project.

## Intent
Let other people use the chart tool as a normal Windows app: install, double-click, chart. No API key, no setup,
no Python, no console. Each person's data is fetched over their own connection; nothing passes through the owner.

## Goals
- One installer, no administrator rights, for Windows 10 and 11 (64-bit).
- The same charts, indicators, pattern detection, drawings and replay as the tool has today.
- Drawings and settings survive restarts and updates.
- New versions are announced inside the app.

## Not included
The Streamlit desk, scanners, portfolio, alerts, email, order placement, accounts, tracking, Mac, Linux, phones.

## It has failed if
- any credential, database or personal file ships;
- it needs a terminal, a key or a config file;
- it disturbs the owner's own chart on 5001, or the desk's cache;
- an update loses someone's drawings.

## Approaches
| | Trade-off |
|---|---|
| **A. Bundled Python in an Edge (WebView2) window: chosen by the owner** | Keeps every feature, least work; updates are announced, not automatic |
| B. Bundled Python in Electron | Updates itself; larger, two toolchains |
| C. Rewrite in JavaScript | No Python; every detector ported and kept in step |

## How it works
1. `desktop/app.py` starts first. It sets `TRADING_CACHE_DIR` to the app's own folder, then imports `chart_server`.
2. It starts the chart server on `127.0.0.1` only, waits until it answers, then opens the window (pywebview, WebView2).
3. Opening the app twice brings the first window forward. Closing the window stops the server.
4. If start-up fails, a plain message says why and where the log is.

`chart_server.py` stays the single source: the browser version and the app run the same code.

## Decisions that came from the code
- **One fixed port, not a free one.** Drawings and settings live in browser storage, which is tied to the port; a
  changing port would lose them. The app uses 47615. If another program holds it, the app says so and stops.
- **User data** goes to `%LOCALAPPDATA%\BramhaCharts` (cache, window storage, logs). Updates never touch it, and
  uninstalling asks before removing it. Code that writes beside its own files is redirected there.
- **The service worker is off in the app.** It has served stale code to installed clients before.
- **The charting library is bundled** (version 4.1.3, loaded from unpkg today), with its licence notice.
- **Requests are refused unless they are addressed to 127.0.0.1 or localhost,** so a website can't reach the server.
- **The reversal calendar shows moon phases only.** They are computed on the person's PC. The yoga dates come from
  scraping drikpanchang.com, which the app must not do from other people's PCs. (Corrected 2026-12-10 while planning:
  the approved draft said the whole calendar is computed.) No `.db` file ships.
- **Links** to other sites and "Learn more" pages open in the person's normal browser. Links to the desk are hidden.

## What ships
An approved list, never a folder copy:
- the Python modules `chart_server` reaches (33 today), without Streamlit;
- the page, the scripts it names, icons, indicator pictures, the policy-events file;
- the wiki concept pages named by an indicator, and no other wiki page (37 today).

The build stops if the package contains a `.db`, `.env`, `.yaml`, `.log` or cookie file, a file off the list, or text
matching a known secret pattern. It also writes the full file list for the owner to read before a release.

## Data and failure
- Yahoo: stock prices. Hyperliquid: crypto, live. NSE and BSE: symbols, filings, options. Stocks refresh about
  every 30 seconds and are not exchange real-time; the app says so.
- Offline or a blocked source: the chart shows cached bars if it has them, and names the source that failed.
- First run shows one short notice: where data comes from, that it can be late or wrong, and that this is a
  research tool, not advice.

## Install and update
- Built with PyInstaller (folder form) and Inno Setup into a per-user installer. If WebView2 is missing, the
  installer adds it using Microsoft's own installer.
- Once a day the app reads a small version file and, if there is a newer version, shows a "Download" button. The
  check sends no identity and can be turned off.
- Installers need a public download page. Proposal: a separate public repository holding only installers, so this
  code repository's visibility doesn't change. Nothing is published without the owner's go-ahead.
- First builds are unsigned, so Windows will warn. Decide on a certificate after a small trial.

## How we know it works
- Tests: file list and secret check; app and browser versions return the same candles and patterns from saved data;
  drawings survive a restart and an update; second launch; port taken; offline start.
- Every existing chart test still passes.
- Final check on a clean Windows machine or Windows Sandbox with no Python: install, chart a stock and a crypto
  pair, draw, restart, uninstall.

## Order of work
1. Run in a window from source, with bundled library, own data folder and fixed port.
2. Package it, with the approved list and the secret check.
3. Installer and clean-machine test.
4. Update notice and first-run notice.
5. Trial with a few people, then signing and public release decisions.

## The owner's decisions before a public release
- Whether Yahoo, NSE, BSE and Hyperliquid terms allow this use.
- Whether the bundled wiki pages and indicator evidence notes may be public.
- The app name (working name: Bramha Charts), code signing, and where downloads live.

## Left to the builder
Window size and icon details, wording of messages, test layout, exact package versions.

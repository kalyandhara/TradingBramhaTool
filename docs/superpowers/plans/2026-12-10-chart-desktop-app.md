# Bramha Charts for Windows: Implementation Plan

> **For agentic workers:** use superpowers:executing-plans, task by task.

**Goal:** Install and double-click the chart tool on Windows, with no key, setup or Python.

**Architecture:** `desktop/app.py` prepares a private data folder, runs the unchanged Flask chart server on a fixed
loopback port, and shows it in a WebView2 window. PyInstaller packages an approved file list; Inno Setup installs it.

**Tech Stack:** Python 3.14, Flask, pywebview 6.2.1, PyInstaller 6.22.3, Inno Setup 6.

**Spec:** docs/superpowers/specs/2026-12-10-chart-desktop-app-design.md

## Global Constraints
- Address `127.0.0.1:47615` only. User data: `%LOCALAPPDATA%\BramhaCharts`.
- `chart_server.py` behaves exactly as before unless `BRAMHA_DESKTOP=1`.
- No `.db`, `.env`, `.yaml`, `.log` or cookie file ships. No Streamlit. No wiki page beyond indicator concepts.
- Windows 10/11 64-bit, no administrator rights. Product name "Bramha Charts".
- Build environment lives outside the repo (`C:\Users\Owner\bramha-charts-build`), so OneDrive doesn't sync it.

## Review Focus
1. Port held by another program: plain message, clean exit. (Task 2)
2. Second double-click: the first window comes forward, no second server. (Task 2)
3. No internet at start: the window opens and the chart names the failed source. (Task 2)
4. A website tries to reach the local server or its websocket: refused. (Task 1)
5. Windows user name with spaces or non-English letters: data folder and launch work. (Tasks 2 and 3)

## Task 1: Server changes the app needs
Files: `tools/chart_server.py`, `tools/chart_dashboard.html:27`, `tools/lightweight_charts.js` (new, 4.1.3),
`tools/reversal_calendar.py`, `tools/test_chart_desktop.py` (new).
Produces: `BRAMHA_DESKTOP=1` mode; `TB_REVERSAL_DB` path override; `build_calendar(years, with_yoga=True, ...)`.
- [x] Tests: page loads no script from another site; `/lightweight_charts.js` is served; in desktop mode a foreign
  `Host` or `Origin` gets 403 and `/sw.js` 404; outside it nothing changes; `with_yoga=False` makes no web request.
- [x] See them fail, implement, see them pass along with every `test_chart*.py`.

## Task 2: The window
Files: `desktop/app.py`, `desktop/requirements.txt`, `desktop/test_app.py`.
Produces: `user_dir() -> Path`, `configure_env(base: Path) -> None`, `port_free(port: int) -> bool`,
`start_server(port: int) -> Server`, `wait_ready(url: str, timeout: float) -> bool`, `main(argv) -> int`,
and `--self-test FILE`, which checks the server without a window and writes JSON.
- [x] Tests: env is set before `chart_server` is imported; a folder with spaces and non-English letters works; taken
  port returns an error code and a message; server answers on 127.0.0.1 and stops.
- [x] Implement, then run it for real: chart a stock and a crypto pair, draw, restart, drawing still there; second
  launch; port taken.

## Task 3: Package
Files: `desktop/manifest.py` (`ship_list() -> list[Path]`, `check(dist: Path) -> list[str]`), `desktop/build.py`,
`desktop/test_manifest.py`.
- [x] Tests: the list holds only the modules `chart_server` reaches, the page's scripts, icons, thumbnails, policy
  CSV and indicator concept pages; a planted `.db`, `.env`, cookie file or secret-looking text fails the check.
- [x] Build, run the check, run `BramhaCharts.exe --self-test`, write `files.txt` for the owner.

## Task 4: Installer
Files: `desktop/installer.iss`, licence notices.
- [x] Per-user install, Start menu entry, WebView2 added if missing, uninstall asks about user data.
- [x] Install, chart, upgrade over the top, uninstall on the owner's PC.
- [x] (Owner, 2026-12-10: all passed; Windows version and WebView2 state not recorded.) The same on a Windows PC with no Python, ideally Windows 10 without WebView2 (the owner's PC runs Windows Home,
  which has no Sandbox). The step that adds WebView2 has not been run.

## Task 5: Notices
Files: `desktop/notices.py` (`newer(current: str, latest: str) -> bool`, `Notices`, `install`), `desktop/notices.js`.
- [x] Tests: version compare; offline is silent; once a day; can be turned off.
- [x] First-run notice: data sources, may be late or wrong, not advice. Include the TradingView attribution link that
  Lightweight Charts asks for.

## Task 6: Trial
Owner decisions first: provider terms, public wiki pages, name, signing, download location.
Download location, chosen 2026-12-10: public repository `kalyandhara/bramha-charts`, installers only. The addresses are set in
`desktop/notices.py`; its files are in the build folder under `public`. Created 2026-12-10 with README and version.json; 0.1.0 released the same day. Per release: upload the installer
as a release first, then change `version.json`.

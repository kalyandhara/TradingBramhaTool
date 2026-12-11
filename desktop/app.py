"""Bramha Charts for Windows: the chart server in its own window.

    python desktop/app.py                     open the app
    python desktop/app.py --self-test F.json  check the server, no window

Design: docs/superpowers/specs/2026-12-10-chart-desktop-app-design.md
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

NAME = "Bramha Charts"
VERSION = "0.1.0"
HOST = "127.0.0.1"
#: Fixed: drawings and settings are stored per port, so another port loses them.
PORT = 47615
SOURCE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "tools"
log = logging.getLogger("bramha_charts")


def user_dir() -> Path:
    """Where this person's cache, drawings and logs live; updates never touch it."""
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "BramhaCharts"


def configure_env(base: Path) -> None:
    """Point everything the chart server writes at `base`. Must run before it is
    imported: its modules read these once, at import."""
    for d in ("cache", "logs", "window", "output"):
        (base / d).mkdir(parents=True, exist_ok=True)
    os.environ.update(BRAMHA_DESKTOP="1", TRADING_CACHE_DIR=str(base / "cache"),
                      TB_OUT_DIR=str(base / "output"),
                      TB_REVERSAL_DB=str(base / "cache" / "moon_phases.db"))


def port_free(port: int) -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


class Server:
    """The chart server on a background thread."""

    def __init__(self, port: int):
        if str(SOURCE) not in sys.path:
            sys.path.insert(0, str(SOURCE))
        import chart_server as cs
        from werkzeug.serving import make_server

        import notices
        notices.install(cs.app, notices.Notices(user_dir(), VERSION),
                        (cs.HERE / "chart_dashboard.html").read_text(encoding="utf-8"))
        cs._hl_start()                                  # live crypto feed
        self.url = f"http://{HOST}:{port}/"
        self._http = make_server(HOST, port, cs.app, threaded=True)
        self._http.daemon_threads = True
        threading.Thread(target=self._http.serve_forever, daemon=True, name="http").start()

    def stop(self) -> None:
        self._http.shutdown()


def start_server(port: int) -> Server:
    return Server(port)


def wait_ready(url: str, timeout: float = 30) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                return r.status == 200
        except OSError:
            time.sleep(0.1)
    return False


def build_moon_phases() -> None:
    """Fill the moon-phase calendar once, in the background (no web request)."""
    import reversal_calendar as rc
    y = date.today().year
    try:
        if not rc.events_in_range(date(y + 1, 1, 1), date(y + 1, 12, 31)):
            rc.build_calendar(list(range(y - 5, y + 2)), with_yoga=False)
    except Exception:
        log.exception("moon phases")


def tell(text: str) -> None:
    log.error(text)
    ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x30)


def first_instance() -> bool:
    """True if no other copy is running. The mutex is held until the process ends."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    first_instance.handle = k.CreateMutexW(None, False, "Local\\BramhaCharts")
    return ctypes.get_last_error() != 183               # ERROR_ALREADY_EXISTS


def show_running() -> bool:
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(u.FindWindowW(None, NAME))
    if not hwnd.value:
        return False
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)                           # restore
    u.SetForegroundWindow(hwnd)
    return True


def self_test(out: Path) -> int:
    """Check the server answers everything the page needs, offline parts only."""
    srv = start_server(PORT)
    res = {}
    try:
        wait_ready(srv.url)
        for p in ("", "lightweight_charts.js", "indicator_catalogue.js", "ind-thumbs/manifest.json",
                  "api/indicator_evidence", "learn/rsi", "desktop/notices.js", "desktop/state"):
            try:
                with urllib.request.urlopen(srv.url + p, timeout=20) as r:
                    res["/" + p] = [r.status, len(r.read())]
            except OSError as e:
                res["/" + p] = [getattr(e, "code", 0), str(e)]
    finally:
        srv.stop()
    ok = all(v[0] == 200 and v[1] for v in res.values())
    out.write_text(json.dumps({"ok": ok, "checks": res}, indent=1), encoding="utf-8")
    return 0 if ok else 1


def open_window(url: str, storage: Path) -> None:
    import webview
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.create_window(NAME, url, width=1440, height=900, min_size=(900, 600),
                          text_select=True)
    # private_mode=False keeps drawings and settings between runs
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(storage))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=NAME)
    ap.add_argument("--self-test", type=Path, metavar="FILE")
    a = ap.parse_args(argv)
    base = user_dir()
    configure_env(base)
    h = RotatingFileHandler(base / "logs" / "app.log", maxBytes=1_000_000, backupCount=2,
                            encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h], force=True)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)   # not one line per request

    if not first_instance():
        if not show_running():
            tell(f"{NAME} is already starting. Try again in a few seconds.")
        return 0
    if not port_free(PORT):
        tell(f"{NAME} can't start because another program is using port {PORT} on this PC.\n\n"
             "Close that program or restart your PC, then try again.")
        return 2
    if a.self_test:
        return self_test(a.self_test)
    try:
        srv = start_server(PORT)
        if not wait_ready(srv.url):
            raise RuntimeError("the chart server did not answer in 30 seconds")
        threading.Thread(target=build_moon_phases, daemon=True).start()
        open_window(srv.url, base / "window")
    except Exception as e:
        log.exception("start-up failed")
        tell(f"{NAME} couldn't start.\n\n{e}\n\nDetails: {base / 'logs' / 'app.log'}")
        return 1
    srv.stop()
    return 0


if __name__ == "__main__":
    code = main()
    logging.shutdown()
    # Not sys.exit: the window's .NET callbacks may still be running, and one that
    # lands while Python is shutting down crashes the app as it closes.
    os._exit(code)

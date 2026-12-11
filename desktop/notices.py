"""The app's own notices: first run, and "a newer version is out".

Only the app has these; the browser version of the chart is served unchanged.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path

import flask

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "desktop"
#: The public repository that holds only installers. VERSION_URL is
#: {"version": "0.2.0"}; change it only after that version's release is up. It can't
#: name a link, so it can announce a version but not send people to another site.
#: Copies already installed ask these addresses: don't rename or move the repository.
VERSION_URL = "https://raw.githubusercontent.com/kalyandhara/bramha-charts/main/version.json"
DOWNLOAD_PAGE = "https://github.com/kalyandhara/bramha-charts/releases/latest"
DAY = 24 * 3600


def _parts(v: str) -> tuple[int, ...] | None:
    if not isinstance(v, str) or not re.fullmatch(r"\d{1,5}(\.\d{1,5}){0,3}", v):
        return None
    return tuple(int(x) for x in (v.split(".") + ["0"] * 3)[:4])


def newer(current: str, latest: str) -> bool:
    a, b = _parts(current), _parts(latest)
    return bool(a and b and b > a)


def _fetch(url: str) -> dict:
    # Plain request: no version, PC or user details are sent.
    req = urllib.request.Request(url, headers={"User-Agent": "BramhaCharts"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.loads(r.read(10_000))


class Notices:
    def __init__(self, base: Path, current: str, url: str = VERSION_URL, page: str = DOWNLOAD_PAGE,
                 fetch=_fetch, clock=time.time):
        self.file = base / "notices.json"
        self.current, self.url, self.page = current, url, page
        self.fetch, self.clock = fetch, clock
        self.lock = threading.RLock()

    def _read(self) -> dict:
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, **changes) -> None:
        with self.lock:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({**self._read(), **changes}), encoding="utf-8")
            tmp.replace(self.file)

    def latest(self) -> str | None:
        """The newer version's number, or None. Asks at most once a day, and
        stays silent when offline."""
        with self.lock:
            d = self._read()
            if not self.url or d.get("updates", True) is False:
                return None
            now, last = self.clock(), d.get("checked")
            if not isinstance(last, (int, float)) or not 0 <= now - last < DAY:
                d = {"checked": now}
                try:
                    d["latest"] = str(self.fetch(self.url)["version"])
                except Exception:       # offline, blocked or a bad reply: try tomorrow
                    pass
                self.save(**d)
                d = self._read()
            v = d.get("latest")
            return v if newer(self.current, v) else None

    def state(self) -> dict:
        d = self._read()
        return {"version": self.current, "seen": d.get("seen") is True,
                "updates": d.get("updates", True) is not False, "can_update": bool(self.url),
                "latest": self.latest(), "page": self.page}


def install(app: flask.Flask, notices: Notices, page: str) -> None:
    """Add the notices to the chart page `page`. Call before the server starts."""
    head, end, tail = page.rpartition("</body>")
    body = f'{head}<script src="/desktop/notices.js"></script>{end}{tail}'

    def index():
        return flask.Response(body, mimetype="text/html", headers={"Cache-Control": "no-cache"})

    def state():
        if flask.request.method == "POST":
            sent = flask.request.get_json(silent=True)
            sent = sent if isinstance(sent, dict) else {}
            changes = {k: sent[k] for k in ("seen", "updates") if k in sent}
            if not changes or not all(isinstance(v, bool) for v in changes.values()):
                flask.abort(400)
            notices.save(**changes)
        return flask.jsonify(notices.state())

    app.view_functions["index"] = index
    app.add_url_rule("/desktop/state", "desktop_state", state, methods=["GET", "POST"])
    app.add_url_rule("/desktop/notices.js", "desktop_notices_js",
                     lambda: flask.send_from_directory(HERE, "notices.js", max_age=0))

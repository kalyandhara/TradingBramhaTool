"""First-run notice and new-version notice."""
import json

import flask
import pytest

import notices as n

DAY = 86400


@pytest.mark.parametrize("current,latest,want", [
    ("0.1.0", "0.2.0", True), ("0.9.0", "0.10.0", True), ("0.1.0", "0.1.0", False),
    ("0.2.0", "0.1.9", False), ("0.1.0", "", False), ("0.1.0", "<b>9</b>", False), ("0.1.0", "1", True)])
def test_newer(current, latest, want):
    assert n.newer(current, latest) is want


@pytest.fixture
def made(tmp_path):
    calls = []

    def make(reply="0.2.0", url="https://example.test/version.json", now=1_000_000.0):
        def fetch(u):
            calls.append(u)
            if isinstance(reply, Exception):
                raise reply
            return {"version": reply}
        return n.Notices(tmp_path, "0.1.0", url=url, page="https://example.test/", fetch=fetch, clock=lambda: now)
    make.calls = calls
    make.file = tmp_path / "notices.json"
    return make


def test_checks_once_a_day_even_after_a_restart(made):
    assert made().latest() == "0.2.0"
    assert made(now=1_000_000.0 + DAY - 60).latest() == "0.2.0" and len(made.calls) == 1
    assert made(now=1_000_000.0 + DAY + 60).latest() == "0.2.0" and len(made.calls) == 2


def test_offline_is_silent_and_not_retried_all_day(made):
    assert made(reply=OSError("offline")).latest() is None
    assert made(reply=OSError("offline")).latest() is None
    assert len(made.calls) == 1


def test_turned_off_means_no_request(made):
    made().save(updates=False)
    assert made().latest() is None and made.calls == []


def test_no_address_yet_means_no_request(made):
    assert made(url="").latest() is None and made.calls == []


def test_an_updated_app_stops_announcing(made):
    made().latest()
    later = made()
    later.current = "0.2.0"
    assert later.latest() is None


def test_a_damaged_settings_file_is_ignored(made):
    made.file.write_text("{broken", encoding="utf-8")
    assert made().state()["seen"] is False


def _client(notice, monkeypatch):
    monkeypatch.setenv("BRAMHA_DESKTOP", "1")
    app = flask.Flask(__name__)
    app.add_url_rule("/", "index", lambda: "never shown")
    n.install(app, notice, "<html><body>chart</body></html>")
    return app.test_client()


def test_the_page_gets_the_notice_and_remembers_the_answer(made, monkeypatch):
    c = _client(made(), monkeypatch)
    page = c.get("/")
    assert b'<script src="/desktop/notices.js"></script></body>' in page.data and "ETag" not in page.headers
    assert c.get("/desktop/notices.js").status_code == 200
    s = c.get("/desktop/state").json
    assert s == {"version": "0.1.0", "seen": False, "updates": True, "can_update": True,
                 "latest": "0.2.0", "page": "https://example.test/"}
    assert c.post("/desktop/state", json={"seen": True, "updates": False, "junk": 1}).status_code == 200
    assert c.get("/desktop/state").json["seen"] is True
    assert json.loads(made.file.read_text(encoding="utf-8")).keys() <= {"seen", "updates", "checked", "latest"}
    assert c.post("/desktop/state", json={"seen": "yes"}).status_code == 400


def test_the_notice_says_what_it_must():
    js = (n.HERE / "notices.js").read_text(encoding="utf-8")
    for words in ("Yahoo Finance", "Hyperliquid", "NSE", "BSE", "late or wrong", "not financial advice",
                  "https://www.tradingview.com/"):
        assert words in js, words
    assert "innerHTML" not in js


def test_the_published_addresses_are_the_installer_repository():
    assert n.VERSION_URL.startswith("https://raw.githubusercontent.com/kalyandhara/bramha-charts/")
    assert n.DOWNLOAD_PAGE.startswith("https://github.com/kalyandhara/bramha-charts/")

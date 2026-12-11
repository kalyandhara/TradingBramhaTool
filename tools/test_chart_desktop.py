"""Desktop-app mode of the chart server (BRAMHA_DESKTOP=1) and what it needs."""
import re
from datetime import date

import pytest

import chart_server as cs
import reversal_calendar as rc

GOOD = {"Host": "127.0.0.1:47615"}


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.setenv("BRAMHA_DESKTOP", "1")


def _get(path, **headers):
    with cs.app.test_client() as c:
        return c.get(path, headers={**GOOD, **headers})


def test_page_loads_no_script_from_another_site():
    html = (cs.HERE / "chart_dashboard.html").read_text(encoding="utf-8")
    assert not re.findall(r'<script[^>]+src="(?:https?:)?//', html)
    r = _get("/lightweight_charts.js")
    assert r.status_code == 200 and b"v4.1.3" in r.data[:400]


def test_a_failed_load_is_visible_and_names_the_source():
    html = (cs.HERE / "chart_dashboard.html").read_text(encoding="utf-8")
    css = html.split(".loading-msg {", 1)[1].split("}", 1)[0]
    assert "z-index" in css              # else the chart canvas covers the message
    assert "no data${feed" in html


def test_desktop_refuses_other_hosts_and_origins(desktop):
    assert _get("/").status_code == 200
    assert _get("/", Host="localhost:47615").status_code == 200
    assert _get("/", Origin="http://127.0.0.1:47615").status_code == 200
    assert _get("/", Host="evil.example").status_code == 403
    assert _get("/api/symbols", Origin="https://evil.example").status_code == 403
    assert _get("/ws", Origin="https://evil.example").status_code == 403
    assert _get("/ws", Origin="null").status_code == 403


def test_desktop_has_no_service_worker(desktop):
    assert _get("/sw.js").status_code == 404


def test_the_normal_server_is_unchanged(monkeypatch):
    monkeypatch.delenv("BRAMHA_DESKTOP", raising=False)
    assert _get("/sw.js").status_code == 200
    assert _get("/", Host="my-pc.tailnet.ts.net").status_code == 200


def test_moon_phases_need_no_web_request(tmp_path, monkeypatch):
    import requests
    monkeypatch.setattr(requests.Session, "request",
                        lambda *a, **k: pytest.fail("made a web request"))
    db = tmp_path / "cal.db"
    rc.build_calendar([2026], with_yoga=False, db_path=db)
    ev = rc.events_in_range(date(2026, 1, 1), date(2026, 12, 31), db_path=db)
    assert len(ev) >= 24 and {e["event_type"] for e in ev} == {"full_moon", "new_moon"}

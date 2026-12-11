"""Only approved files ship, and private ones stop the build."""
import shutil
from pathlib import Path

import pytest

import manifest as m


@pytest.fixture
def built(tmp_path):
    for rel in m.ship_list():
        to = tmp_path / m.shipped_name(rel)
        to.parent.mkdir(parents=True, exist_ok=True)
        if rel.suffix == ".py":
            to.write_bytes(b"compiled")
        else:
            shutil.copy(m.ROOT / rel, to)
    return tmp_path


def test_the_list_holds_the_chart_and_nothing_of_the_desk():
    names = {p.as_posix() for p in m.ship_list()}
    for want in ("tools/chart_server.py", "tools/chart_dashboard.html", "tools/lightweight_charts.js",
                 "tools/chart_drawings.js", "tools/ind-thumbs/manifest.json", "data/events/policy_events.csv"):
        assert want in names
    for no in ("dashboard_app", "portfolio_db", "screener_login", "email_delivery", "alert_watcher",
               "rec_audit", "test_", "backup"):
        assert not [n for n in names if no in n], no
    wiki = [n for n in names if n.startswith("trading-wiki")]
    assert wiki and all(n.startswith("trading-wiki/wiki/concepts/") for n in wiki)
    assert "streamlit" not in m.modules()[1]


def test_an_approved_folder_passes(built):
    assert m.check(built) == []


@pytest.mark.parametrize("name,body", [
    ("tools/trading_bramha.db", b"x"), (".env", b"A=1"), ("tools/email_config.yaml", b"x"),
    ("lib/screener_cookies.json", b"{}"), ("tools/rec_audit.pyc", b"x"),
    ("trading-wiki/wiki/log.md", b"x")])
def test_a_planted_file_stops_the_build(built, name, body):
    p = built / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    assert any(name in x for x in m.check(built))


@pytest.mark.parametrize("text", [
    b"sessionid=" + b"a1b2c3d4" * 4, b'password = "abcd efgh ijkl mnop"', b"someone@gmail.com",
    b"C:\\Users\\Owner\\x", b"ghp_" + b"A" * 36])
def test_secret_looking_text_stops_the_build(built, text):
    with (built / "tools" / "cpr.js").open("ab") as f:
        f.write(b"\n// " + text)
    assert any("cpr.js" in x for x in m.check(built))


def test_a_missing_file_is_reported(built):
    (built / "tools" / "cpr.js").unlink()
    assert "tools/cpr.js: missing" in m.check(built)


def test_only_the_public_certificate_list_is_excused(built):
    for name in ("certifi/cacert.pem", "other/cacert.pem"):
        (built / name).parent.mkdir(exist_ok=True)
        (built / name).write_bytes(b"public")
    assert [x for x in m.check(built)] == ["other/cacert.pem: this kind of file must not ship"]

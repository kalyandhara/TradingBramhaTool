"""The Windows app's launcher. Each test gets its own process where the chart
server is imported, because its modules read their folders once."""
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import app

HERE = Path(__file__).resolve().parent


def _run(code: str, local: Path) -> str:
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", f"import sys; sys.path.insert(0, {str(HERE)!r})\n{code}"],
                       capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env={**os.environ, "LOCALAPPDATA": str(local)})
    assert r.returncode == 0, r.stderr
    return r.stdout


def _free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_everything_is_written_under_the_persons_own_folder(tmp_path):
    local = tmp_path / "José कल्याण AppData"
    out = _run("import app; b=app.user_dir(); app.configure_env(b); sys.path.insert(0,str(app.SOURCE))\n"
               "import chart_server, cache_paths, out_paths, reversal_calendar as rc, json\n"
               "app.build_moon_phases()\n"
               "from datetime import date\n"
               "print(json.dumps([str(cache_paths.CACHE_ROOT), str(out_paths.OUT_DIR), str(rc.DB_PATH),"
               " len(rc.events_in_range(date.today().replace(month=1,day=1), date.today().replace(month=12,day=31)))]))",
               local)
    *paths, n = json.loads(out.splitlines()[-1])
    assert all(p.startswith(str(local / "BramhaCharts")) for p in paths), paths
    assert n >= 24


def test_server_answers_on_this_pc_and_stops(tmp_path):
    port = _free()
    out = _run(f"import app, time; app.configure_env(app.user_dir()); s=app.start_server({port})\n"
               f"print(app.wait_ready(s.url), app.port_free({port})); s.stop()", tmp_path)
    assert out.split()[-2:] == ["True", "False"]


def test_a_taken_port_is_reported_not_crashed(tmp_path, monkeypatch):
    said = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(app, "tell", said.append)
    monkeypatch.setattr(app, "first_instance", lambda: True)
    monkeypatch.setattr(app.os, "environ", dict(os.environ))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); s.listen()
        monkeypatch.setattr(app, "PORT", s.getsockname()[1])
        assert app.main([]) == 2
    assert "another program" in said[0]


def test_a_second_copy_shows_the_first_and_exits(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(app.os, "environ", dict(os.environ))
    monkeypatch.setattr(app, "first_instance", lambda: False)
    monkeypatch.setattr(app, "show_running", lambda: shown.append(1) or True)
    assert app.main([]) == 0 and shown

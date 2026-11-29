"""backup.py: consistent DB copies with secrets blanked, GFS rotation, cache mirror.

Policy: trading-wiki/DATA_RETENTION_POLICY.md (Backup). All paths are tmp_path.
"""
from __future__ import annotations

import sqlite3
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import backup as bk  # noqa: E402

SECRET = "s3cret-session-value"


def _dbs(tools: Path) -> None:
    tools.mkdir(exist_ok=True)
    con = sqlite3.connect(tools / "trading_bramha.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO settings VALUES (?, ?)", [
        ("screener_sessionid", SECRET), ("digest_gmail_app_pw", SECRET),
        ("total_capital", "100000")])
    con.commit()
    con.close()
    con = sqlite3.connect(tools / "rec_audit.db")
    con.execute("CREATE TABLE audit_runs (as_of TEXT)")
    con.execute("INSERT INTO audit_runs VALUES ('2026-11-28')")
    con.commit()
    con.close()


def test_db_zip_is_consistent_and_secrets_are_blanked(tmp_path):
    tools, dest, local = tmp_path / "tools", tmp_path / "bk", tmp_path / "local"
    _dbs(tools)
    z, notes = bk.backup_dbs(tools, dest / "db", date(2026, 11, 29), staging_parent=local)
    assert z.name == "TradingBramha-db-2026-11-29.zip"
    out = tmp_path / "x"
    with zipfile.ZipFile(z) as zf:
        assert sorted(zf.namelist()) == ["rec_audit.db", "trading_bramha.db"]
        zf.extractall(out)
    raw = (out / "trading_bramha.db").read_bytes()
    assert SECRET.encode() not in raw               # not even in free pages
    con = sqlite3.connect(out / "trading_bramha.db")
    vals = dict(con.execute("SELECT key, value FROM settings"))
    con.close()
    assert vals == {"screener_sessionid": "", "digest_gmail_app_pw": "",
                    "total_capital": "100000"}
    # the live DB keeps its secrets
    con = sqlite3.connect(tools / "trading_bramha.db")
    assert con.execute("SELECT value FROM settings WHERE key='screener_sessionid'"
                       ).fetchone()[0] == SECRET
    con.close()
    assert all("ok" in n for n in notes)
    # only the finished zip ever lands in the synced root; staging is cleaned up
    assert [p.name for p in (dest / "db").iterdir()] == [z.name]
    assert list(local.iterdir()) == []


def test_staging_is_local_not_in_the_synced_backup_root():
    assert bk.default_staging_parent() == bk.CACHE_ROOT.parent
    assert bk.default_backup_root() not in bk.default_staging_parent().parents


def test_failed_check_publishes_nothing(tmp_path, monkeypatch):
    tools, out, local = tmp_path / "tools", tmp_path / "bk" / "db", tmp_path / "local"
    _dbs(tools)
    monkeypatch.setattr(bk, "_copy_db", lambda src, dst: (
        dst.write_bytes(b"x"), f"{src.name}: *** corrupt")[1])
    try:
        bk.backup_dbs(tools, out, date(2026, 11, 29), staging_parent=local)
        raise AssertionError("expected BackupCheckFailed")
    except bk.BackupCheckFailed as e:
        assert "corrupt" in str(e)
    assert list(out.iterdir()) == [] and list(local.iterdir()) == []


def test_failed_backup_does_not_rotate(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRADING_BACKUP_DIR", str(tmp_path / "bk"))
    rotated = []

    def boom(*a, **k):
        raise bk.BackupCheckFailed("x.db: corrupt")

    monkeypatch.setattr(bk, "backup_dbs", boom)
    monkeypatch.setattr(bk, "rotate", lambda d: rotated.append(d) or [])
    assert bk.main(["--no-mirror"]) == 1
    assert rotated == []
    assert "nothing published, no rotation" in capsys.readouterr().out


def test_keep_set_is_7_daily_4_weekly_6_monthly():
    today = date(2026, 11, 29)
    days = [today - timedelta(days=i) for i in range(400)]
    keep = bk.keep_set(days)
    daily = set(days[:7])
    assert daily <= keep
    # newest backup of each of the 4 newest ISO weeks, and of the 6 newest months
    assert date(2026, 11, 22) in keep and date(2026, 11, 15) in keep
    assert date(2026, 10, 31) in keep and date(2026, 6, 30) in keep
    assert date(2026, 5, 31) not in keep
    assert len(keep) <= 7 + 4 + 6


def test_rotate_deletes_only_dated_zips_outside_the_keep_set(tmp_path):
    d = tmp_path / "db"
    d.mkdir()
    today = date(2026, 11, 29)
    for i in range(40):
        (d / f"TradingBramha-db-{today - timedelta(days=i)}.zip").write_bytes(b"z")
    (d / "notes.txt").write_text("mine")
    removed = bk.rotate(d)
    left = sorted(p.name for p in d.iterdir())
    assert "notes.txt" in left
    assert f"TradingBramha-db-{today}.zip" in left
    assert len(removed) == 40 - (len(left) - 1)


def test_cache_mirror_copies_b_only_and_is_incremental(tmp_path):
    cache, dest = tmp_path / "cache", tmp_path / "mirror"
    for rel in ("cardinality_deep/A.csv", "b19_verdicts/v.json", "plan_frames.pkl",
                "pw_screener_profile/Default/Cookies", "scanner_daily_1.json",
                "screener_session.json", "concalls/X.json", "ownership/Y.json"):
        p = cache / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel)
    n, nbytes = bk.mirror_cache(cache, dest)
    got = sorted(str(p.relative_to(dest)).replace("\\", "/")
                 for p in dest.rglob("*") if p.is_file())
    assert got == ["b19_verdicts/v.json", "cardinality_deep/A.csv", "plan_frames.pkl"]
    assert n == 3 and nbytes > 0
    assert bk.mirror_cache(cache, dest) == (0, 0)          # nothing changed
    (cache / "b19_verdicts" / "v.json").write_text("changed, longer")
    assert bk.mirror_cache(cache, dest)[0] == 1


def test_default_backup_root_is_beside_the_repo_not_in_it():
    root = bk.default_backup_root()
    assert root.name == "TradingBramha-backup"
    assert bk.REPO not in root.parents and root != bk.REPO

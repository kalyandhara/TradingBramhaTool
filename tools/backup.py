#!/usr/bin/env python3
"""backup.py — nightly backup of the desk's DBs and its keep-forever cache.

Policy: trading-wiki/DATA_RETENTION_POLICY.md (Backup). Since 2026-11-29 the
cache lives outside OneDrive, so its frozen study inputs had one copy; the DBs
sit in OneDrive, which can upload a torn copy of a SQLite file mid-write.

    py -3 tools/backup.py              # back up now
    py -3 tools/backup.py --dry-run    # say what it would do

What it writes, under <root> = $TRADING_BACKUP_DIR or
OneDrive\\Documents\\Trading\\TradingBramha-backup (beside the repo, synced by
OneDrive, written once and never modified — safe for OneDrive):

  * db/TradingBramha-db-YYYY-MM-DD.zip — every tools/*.db, copied with SQLite's
    online backup API (consistent even while a job writes), checked with
    PRAGMA quick_check. Secrets in `settings` (SECRET_SETTINGS) are blanked in
    the copy with secure_delete + VACUUM, so the value is not left in free
    pages. Restoring therefore means re-entering those two values.
    Rotation keeps 7 daily, the newest of 4 weeks and of 6 months.
  * cache/ — an incremental mirror of the category-(b) cache: the keep-forever
    folders named in retention.RULES plus loose files in the cache root, minus
    the scanner snapshots (category c) and the screener session (category d).
    Files are copied when new or changed and never deleted from the mirror.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from datetime import date
from pathlib import Path

from cache_paths import CACHE_ROOT

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

SECRET_SETTINGS = ("screener_sessionid", "digest_gmail_app_pw")
KEEP_DAILY, KEEP_WEEKLY, KEEP_MONTHLY = 7, 4, 6
ZIP_RE = re.compile(r"^TradingBramha-db-(\d{4}-\d{2}-\d{2})\.zip$")
#: Loose cache-root files that are not category (b).
LOOSE_EXCLUDE = ("scanner_daily_*", "screener_session.json", "*.tmp")


def default_backup_root() -> Path:
    override = os.environ.get("TRADING_BACKUP_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return REPO.parents[1] / "TradingBramha-backup"


# ── DBs ──────────────────────────────────────────────────────────────────────
def _copy_db(src: Path, dst: Path) -> str:
    """Online-backup `src` into `dst`, blank secrets, check it. Returns a note."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=60)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        s.close()
    try:
        d.execute("PRAGMA journal_mode=DELETE")
        has_settings = d.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                 "AND name='settings'").fetchone()
        if has_settings:
            d.execute("PRAGMA secure_delete=ON")
            d.execute(f"UPDATE settings SET value='' WHERE key IN "
                      f"({','.join('?' * len(SECRET_SETTINGS))})", SECRET_SETTINGS)
            d.commit()
            d.execute("VACUUM")
        check = d.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        d.close()
    return f"{src.name}: {check}"


def backup_dbs(tools: Path, out_dir: Path, day: date) -> tuple[Path, list[str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = out_dir / ".staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    final = out_dir / f"TradingBramha-db-{day.isoformat()}.zip"
    tmp = final.with_name(final.name + ".tmp")
    notes = []
    try:
        for src in sorted(tools.glob("*.db")):
            notes.append(_copy_db(src, staging / src.name))
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in sorted(staging.iterdir()):
                zf.write(f, f.name)
        os.replace(tmp, final)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if tmp.exists():
            tmp.unlink()
    return final, notes


def keep_set(days: list[date]) -> set[date]:
    """Grandfather-father-son: the newest KEEP_DAILY dates, plus the newest date
    of each of the KEEP_WEEKLY newest ISO weeks and KEEP_MONTHLY newest months."""
    ds = sorted(set(days), reverse=True)
    keep = set(ds[:KEEP_DAILY])
    for key, n in ((lambda d: d.isocalendar()[:2], KEEP_WEEKLY),
                   (lambda d: (d.year, d.month), KEEP_MONTHLY)):
        seen: list = []
        for d in ds:                       # newest first: first hit is the newest
            k = key(d)
            if k not in seen:
                seen.append(k)
                if len(seen) > n:
                    break
                keep.add(d)
    return keep


def rotate(out_dir: Path) -> list[Path]:
    dated = {}
    for p in out_dir.glob("TradingBramha-db-*.zip"):
        m = ZIP_RE.match(p.name)
        if m:
            dated[date.fromisoformat(m.group(1))] = p
    keep = keep_set(list(dated))
    removed = [p for d, p in sorted(dated.items()) if d not in keep]
    for p in removed:
        p.unlink()
    return removed


# ── cache mirror ─────────────────────────────────────────────────────────────
def b_folders() -> list[str]:
    import retention
    out = []
    for r in retention.RULES:
        if r.category == "b":
            for t in r.targets:
                root, _, rest = t.partition(":")
                if root == "cache" and rest.endswith("/"):
                    out.append(rest.rstrip("/"))
    return sorted(out)


def _mirror_sources(cache: Path) -> list[Path]:
    import fnmatch
    files = [p for p in cache.iterdir() if p.is_file()
             and not any(fnmatch.fnmatch(p.name, pat) for pat in LOOSE_EXCLUDE)]
    for d in b_folders():
        if (cache / d).is_dir():
            files += [p for p in (cache / d).rglob("*") if p.is_file()]
    return sorted(files)


def mirror_cache(cache: Path, dest: Path, *, dry_run: bool = False) -> tuple[int, int]:
    """Copy new or changed (b) files. Returns (files copied, bytes copied)."""
    n = nbytes = 0
    for src in _mirror_sources(cache):
        dst = dest / src.relative_to(cache)
        st = src.stat()
        if dst.exists():
            dt = dst.stat()
            if dt.st_size == st.st_size and abs(dt.st_mtime - st.st_mtime) < 2:
                continue
        n += 1
        nbytes += st.st_size
        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    return n, nbytes


# ── main ─────────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Back up the desk's DBs and (b) cache.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-mirror", action="store_true", help="DBs only")
    args = ap.parse_args(argv)
    root = default_backup_root()
    print(f"Backup root: {root}")
    if args.dry_run:
        dbs = sorted(HERE.glob("*.db"))
        mb = sum(p.stat().st_size for p in dbs) / 1e6
        n, nb = (0, 0) if args.no_mirror else mirror_cache(CACHE_ROOT, root / "cache",
                                                           dry_run=True)
        print(f"##RESULT dry run · would zip {len(dbs)} DBs ({mb:.0f} MB raw)"
              f" · would mirror {n} files / {nb / 1e6:.1f} MB")
        return 0
    ok = True
    try:
        z, notes = backup_dbs(HERE, root / "db", date.today())
        for note in notes:
            print(f"  {note}")
            ok = ok and note.endswith(": ok")
        removed = rotate(root / "db")
        db_part = (f"db zip {z.stat().st_size / 1e6:.1f} MB ({len(notes)} DBs, "
                   f"{'checks ok' if ok else 'CHECK FAILED'}) · rotated {len(removed)}")
    except (OSError, sqlite3.Error) as e:
        ok = False
        db_part = f"DB BACKUP FAILED: {type(e).__name__}: {e}"
    if args.no_mirror:
        mirror_part = "mirror skipped"
    else:
        try:
            n, nb = mirror_cache(CACHE_ROOT, root / "cache")
            mirror_part = f"mirror +{n} files / {nb / 1e6:.1f} MB"
        except OSError as e:
            ok = False
            mirror_part = f"MIRROR FAILED: {e}"
    print(f"##RESULT {db_part} · {mirror_part}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Build dist/BramhaCharts (folder with BramhaCharts.exe), refuse it if anything
unapproved got in, then wrap it as BramhaCharts-Setup-<version>.exe.

    C:\\Users\\Owner\\bramha-charts-build\\venv\\Scripts\\python.exe desktop/build.py

Output goes to the build folder outside the repo, so OneDrive doesn't sync it.
"""
from __future__ import annotations

import importlib.metadata
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

import app
import manifest as m

HERE = Path(__file__).resolve().parent
OUT = Path(sys.prefix).parent                    # next to the build venv
STAGE, DIST = OUT / "stage", OUT / "dist"
ISCC = OUT / "inno" / "ISCC.exe"                 # Inno Setup 6.7.3
BUILD_ONLY = {"pip", "pytest", "pluggy", "iniconfig", "pillow", "setuptools", "altgraph", "pefile",
              "pywin32-ctypes", "pyinstaller-hooks-contrib"}


def stage() -> None:
    shutil.rmtree(STAGE, ignore_errors=True)
    for rel in m.ship_list():
        to = STAGE / m.shipped_name(rel)
        to.parent.mkdir(parents=True, exist_ok=True)
        if rel.suffix == ".py":
            # -OO drops comments' remains and docstrings; dfile keeps this PC's path out
            py_compile.compile(str(m.ROOT / rel), cfile=str(to), dfile=rel.name, doraise=True,
                               optimize=2, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        else:
            shutil.copy2(m.ROOT / rel, to)


def freeze() -> Path:
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", "BramhaCharts", "--icon", str(m.TOOLS / "icon-512.png"),
           "--distpath", str(DIST), "--workpath", str(OUT / "work"), "--specpath", str(OUT / "work"),
           "--collect-data", "yfinance", "--hidden-import", "webview.platforms.edgechromium"]
    for name in m.modules()[1]:
        cmd += ["--hidden-import", name]
    for name in (*m.NOT_SHIPPED, "tkinter", "matplotlib", "scipy", "pytest", "IPython"):
        cmd += ["--exclude-module", name]
    for top in ("tools", "data", "trading-wiki", "desktop"):
        cmd += ["--add-data", f"{STAGE / top};{top}"]
    subprocess.run([*cmd, str(HERE / "app.py")], check=True)
    return DIST / "BramhaCharts"


def licences() -> str:
    """Notices of everything bundled; most of these licences require a copy."""
    apache = next(p.read_text(encoding="utf-8") for d in importlib.metadata.distributions(name="yfinance")
                  for p in map(Path, map(d.locate_file, d.files)) if p.name.startswith("LICENSE"))
    parts = [("TradingView Lightweight Charts 4.1.3 (Apache-2.0)",
              "Copyright (c) 2024 TradingView, Inc. https://www.tradingview.com/\n\n" + apache),
             (f"Python {sys.version.split()[0]}",
              (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8", errors="replace"))]
    for d in sorted(importlib.metadata.distributions(), key=lambda d: d.name.lower()):
        if d.name.lower() in BUILD_ONLY:
            continue
        files = [Path(d.locate_file(f)) for f in d.files or []
                 if any(k in Path(str(f)).name.upper() for k in ("LICEN", "COPYING", "NOTICE"))]
        text = "\n\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files if f.is_file()
                           and f.suffix.lower() not in (".py", ".pyc"))
        parts.append((f"{d.name} {d.version}", text or f"Licence: {d.metadata.get('License') or 'MIT'}"))
    rule = "=" * 78
    return "\n\n".join(f"{rule}\n{title}\n{rule}\n\n{text.strip()}" for title, text in parts)


def installer(folder: Path) -> Path:
    from PIL import Image
    ico = OUT / "work" / "app.ico"
    Image.open(m.TOOLS / "icon-512.png").save(ico, sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
    subprocess.run([str(ISCC), "/Qp", f"/DAppVersion={app.VERSION}", f"/DSource={folder}",
                    f"/DOutput={OUT}", f"/DIcon={ico}", str(HERE / "installer.iss")], check=True)
    return OUT / f"BramhaCharts-Setup-{app.VERSION}.exe"


def main() -> int:
    stage()
    folder = freeze()
    (folder / "Licences.txt").write_text(licences(), encoding="utf-8")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    (OUT / "files.txt").write_text("\n".join(p.relative_to(folder).as_posix() for p in files),
                                   encoding="utf-8")
    bad = m.check(folder / "_internal")
    print(f"\n{folder}\n{len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.0f} MB, "
          f"list in {OUT / 'files.txt'}")
    if bad:
        print("\nNOT SAFE TO SHARE:\n" + "\n".join(bad))
        shutil.rmtree(folder)                       # a refused build must not be handed out
        return 1
    print("Private-file check: ok", flush=True)
    setup = installer(folder)
    print(f"{setup}  {setup.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

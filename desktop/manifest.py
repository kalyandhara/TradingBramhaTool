"""What may ship in the Windows app, and the check that nothing else does.

The list is derived, never a folder copy: the modules chart_server reaches, the
scripts its page names, and the few data files they read.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
#: Desk-only packages some shared modules import lazily; the chart never calls them.
NOT_SHIPPED = frozenset({"streamlit"})

BAD_SUFFIX = (".db", ".sqlite", ".sqlite3", ".env", ".yaml", ".yml", ".log", ".pem", ".key",
              ".db-wal", ".db-shm")
BAD_NAME = re.compile(r"cookie|credential|secret|password|alert_config|^\.env", re.I)
#: The public list of certificate authorities, which HTTPS needs. Not a secret.
ALLOWED_ANYWAY = frozenset({"certifi/cacert.pem"})
#: Text that looks like a secret or identifies the owner's PC.
BAD_TEXT = {
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/=]{20}"),
    "access token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16}"
                               rb"|sk-[A-Za-z0-9_-]{30,}|xox[abprs]-[\w-]{20,}|AIza[\w-]{35})"),
    "session cookie": re.compile(rb"(?:sessionid|csrftoken)\s*[=:]\s*['\"]?[A-Za-z0-9]{24,}", re.I),
    "app password": re.compile(rb"password['\"]?\s*[=:]\s*['\"][a-z]{4} ?[a-z]{4} ?[a-z]{4} ?[a-z]{4}['\"]", re.I),
    "email address": re.compile(rb"[\w.+-]+@(?:gmail|outlook|yahoo|hotmail)\.\w+", re.I),
    "path on the owner's PC": re.compile(rb"[A-Za-z]:(?:\\\\|\\|/)+Users(?:\\\\|\\|/)+Owner", re.I),
}


def _imports(path: Path) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            out.add(n.module)
    return out


def modules() -> tuple[list[Path], list[str]]:
    """(our modules the chart server reaches, the outside packages they import)."""
    seen: dict[str, Path] = {}
    outside: set[str] = set()
    todo = ["chart_server"]
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen[m] = TOOLS / f"{m}.py"
        for name in _imports(seen[m]):
            top = name.split(".")[0]
            if (TOOLS / f"{top}.py").is_file():
                todo.append(top)
            elif top not in NOT_SHIPPED:
                outside.add(name)
    return sorted(seen.values()), sorted(outside)


def data_files() -> list[Path]:
    page = TOOLS / "chart_dashboard.html"
    out = [page, TOOLS / "manifest.webmanifest"]
    out += [TOOLS / f"icon-{n}.png" for n in ("192", "512", "maskable-512")]
    out += [TOOLS / s for s in re.findall(r'src="/([A-Za-z0-9_]+\.js)"', page.read_text(encoding="utf-8"))]
    thumbs = TOOLS / "ind-thumbs"
    out += [thumbs / "manifest.json", *sorted(thumbs.glob("*.webp"))]
    out.append(ROOT / "data" / "events" / "policy_events.csv")
    out.append(ROOT / "desktop" / "notices.js")
    js = (TOOLS / "indicator_catalogue.js").read_text(encoding="utf-8")
    cat = json.loads(js.split("/*JSON-BEGIN*/", 1)[1].split("/*JSON-END*/", 1)[0])
    wiki = ROOT / "trading-wiki" / "wiki"
    for c in sorted({v["concept"] for v in cat.values() if v.get("concept")}):
        if re.fullmatch(r"concepts/[A-Za-z0-9_.-]+\.md", c) and (wiki / c).is_file():
            out.append(wiki / c)
    return out


def ship_list() -> list[Path]:
    """Every file of ours that goes in, relative to the repo root. Python modules
    are listed as .py here and ship compiled (.pyc), without comments."""
    files = modules()[0] + data_files()
    missing = [p for p in files if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"listed but not on disk: {missing}")
    return sorted({p.relative_to(ROOT) for p in files})


def shipped_name(rel: Path) -> Path:
    return rel.with_suffix(".pyc") if rel.suffix == ".py" else rel


def check(inner: Path) -> list[str]:
    """Problems in a built app folder (`inner` holds tools/, data/, trading-wiki/)."""
    allowed = {shipped_name(p) for p in ship_list()}
    ours = ("tools", "data", "trading-wiki", "desktop")
    root = inner.parent if inner.name == "_internal" else inner
    problems, found = [], set()
    for p in sorted(x for x in root.rglob("*") if x.is_file()):
        name = p.relative_to(root).as_posix()
        public = inner in p.parents and p.relative_to(inner).as_posix() in ALLOWED_ANYWAY
        if not public and (p.name.lower().endswith(BAD_SUFFIX) or BAD_NAME.search(p.name)):
            problems.append(f"{name}: this kind of file must not ship")
        mine = inner in p.parents and p.relative_to(inner).parts[0] in ours
        if mine:
            rel = p.relative_to(inner)
            found.add(rel)
            if rel not in allowed:
                problems.append(f"{name}: not on the approved list")
        body = p.read_bytes()
        problems += [f"{name}: contains something like a {what}" for what, rx in BAD_TEXT.items()
                     if (mine or what in ("private key", "path on the owner's PC")) and rx.search(body)]
    problems += [f"{p.as_posix()}: missing" for p in sorted(allowed - found)]
    return problems


if __name__ == "__main__":
    bad = check(Path(sys.argv[1]))
    print("\n".join(bad) or "ok")
    sys.exit(bool(bad))

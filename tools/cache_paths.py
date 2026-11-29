"""Where the desk keeps its cache (bars, ownership, earnings, study output...).

The cache lives outside the repo, so OneDrive does not sync it and code tools
do not index it:

    %LOCALAPPDATA%\\TradingBramha\\cache       (default)
    $TRADING_CACHE_DIR                       (override, any absolute path)

Every module builds cache paths from CACHE_ROOT; nothing should spell
`tools/cache` any more. tools/cache_paths.js is the Node twin and must agree.
"""
from __future__ import annotations

import os
from pathlib import Path


def cache_root() -> Path:
    override = os.environ.get("TRADING_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    base = os.environ.get("LOCALAPPDATA", "").strip()
    local = Path(base) if base else Path.home() / "AppData" / "Local"
    return local / "TradingBramha" / "cache"


CACHE_ROOT: Path = cache_root()
CACHE_ROOT.mkdir(parents=True, exist_ok=True)

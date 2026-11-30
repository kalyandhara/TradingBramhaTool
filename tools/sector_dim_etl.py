#!/usr/bin/env python3
"""
sector_dim_etl.py — ETL that builds the sector_dim SCD2 table from free sources.

Builds and maintains `sector_dim` (see `portfolio_db.py`), a slowly changing
dimension that tracks every version of (symbol, exchange, sector) with an
effective date range, plus `listed_status` so listings and delistings are
soft-tracked instead of hard-deleted.

Sources (all free, none of them on a render path — Home never fetches on load):

  • NSE index-constituent CSVs (nse_universe.fetch_constituents) — symbol, name,
    NSE macro-sector label (the CSV's "Industry" column), ISIN. No 403 endpoint.
  • BSE bhavcopy (symbol_directory._fetch_bse_live) — symbol, name, no sector.
  • screener.in (industry_map.load) — optional enrichment, sector + industry.

CLI (manual / scheduled job only):
    py -3.14 tools/sector_dim_etl.py --refresh
    py -3.14 tools/sector_dim_etl.py --refresh --sources nse --run-date 2026-11-30 --screener-enrich
"""

from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta

import industry_map
import nse_universe as nu
import portfolio_db as pdb
import sectors
import symbol_directory as symdir

log = logging.getLogger(__name__)

_SOURCE_NSE = "nse"
_SOURCE_BSE = "bse"

#: Attributes compared when deciding whether a current row needs a new version.
_COMPARE_COLS = ("sector", "industry", "name", "isin")


def _prior_day(run_date: str) -> str:
    """run_date minus one calendar day, as YYYY-MM-DD (effective_to for closes)."""
    return (date.fromisoformat(run_date) - timedelta(days=1)).isoformat()


def _collect_candidates(sources: tuple[str, ...], universe: str | None):
    """Collect candidate symbols from the enabled sources.

    Returns a list of dicts:
        {symbol, exchange, name, isin, nse_sector, source}

    Deduplicated by (symbol, exchange). NSE is collected first so an NSE row
    wins any same-exchange duplicate across indices; BSE rows are added only
    when no NSE row exists for the same (symbol, "BSE") key.
    """
    candidates: dict[tuple[str, str], dict] = {}

    # ── NSE: every index in INDEX_CSVS (or just `universe` when given) ──────
    if "nse" in sources:
        indices = [universe] if universe else list(nu.INDEX_CSVS)
        for index in indices:
            try:
                rows = nu.fetch_constituents(index)
            except Exception as e:  # network / parse failure — log and continue
                log.warning("sector_dim_etl: NSE %s fetch failed: %s", index, e)
                continue
            for r in rows:
                sym = str(r.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                key = (sym, "NSE")
                if key in candidates:
                    continue  # first index wins; dedupe by (symbol, exchange)
                candidates[key] = {
                    "symbol": sym,
                    "exchange": "NSE",
                    "name": str(r.get("name") or "").strip() or None,
                    "isin": str(r.get("isin") or "").strip() or None,
                    "nse_sector": str(r.get("industry") or "").strip() or None,
                    "source": _SOURCE_NSE,
                }

    # ── BSE: daily bhavcopy (symbol + name only, no sector) ─────────────────
    if "bse" in sources:
        try:
            rows = symdir._fetch_bse_live() or []
        except Exception as e:  # network failure — log and continue
            log.warning("sector_dim_etl: BSE fetch failed: %s", e)
            rows = []
        for r in rows:
            sym = str(r.get("symbol") or "").strip().upper()
            if sym.endswith(".BO"):
                sym = sym[:-3]  # canonical bare symbol; exchange column carries "BSE"
            if not sym:
                continue
            key = (sym, "BSE")
            if key in candidates:
                continue  # NSE preferred on collision
            candidates[key] = {
                "symbol": sym,
                "exchange": "BSE",
                "name": str(r.get("name") or "").strip() or None,
                "isin": None,
                "nse_sector": None,
                "source": _SOURCE_BSE,
            }

    return list(candidates.values())


def _classify(candidates: list[dict], screener_enrich: bool) -> None:
    """Classify each candidate's sector (+ optional industry) in place.

    NSE: sector = NSE industry label when it is a canonical NSE macro sector.
    screener_enrich: for candidates still without a sector, load screener.in and
    map its sector/industry levels onto the canonical vocabulary via
    sectors.from_yahoo; unresolved -> sector None, industry None.
    """
    for c in candidates:
        c["sector"] = None
        c["industry"] = None
        label = c.get("nse_sector")
        if label and label in sectors.CANONICAL:
            c["sector"] = label

    if screener_enrich:
        need = [c for c in candidates if c["sector"] is None]
        syms = [c["symbol"] for c in need]
        if syms:
            enriched = industry_map.load(syms)  # {symbol: {macro, sector, industry, basic}}
            for c in need:
                entry = enriched.get(c["symbol"])
                if not entry:
                    continue  # unresolved — sector None, industry None (honest hole)
                c["industry"] = entry.get("industry") or None
                # industry level first (more granular), then sector level; both
                # map onto the canonical vocabulary, None when unmappable.
                c["sector"] = sectors.from_yahoo(entry.get("sector"), entry.get("industry"))


def refresh(universe: str | None = None,
            sources: tuple[str, ...] = ("nse", "bse"),
            run_date: str | None = None,
            screener_enrich: bool = False) -> dict:
    """Refresh the sector_dim SCD2 table for `run_date`.

    Steps:
      1. collect candidate symbols from NSE and/or BSE,
      2. classify each candidate's sector (+ optional screener.in industry),
      3. diff against the current (is_current = 1) state,
      4. persist closes + inserts in ONE transaction,
      5. feed the current slice into the monthly sector_map render cache.

    Returns {inserted, closed, reclassified, delisted, unchanged,
             total_current, run_date}.
    """
    run_date = run_date or date.today().isoformat()
    effective_to = _prior_day(run_date)
    now = datetime.now().isoformat(timespec="seconds")

    sources = tuple(s for s in sources if s in ("nse", "bse")) or ("nse", "bse")
    if universe and universe not in nu.INDEX_CSVS:
        raise ValueError(f"unknown universe {universe!r}; known: {sorted(nu.INDEX_CSVS)}")

    candidates = _collect_candidates(sources, universe)
    _classify(candidates, screener_enrich)

    pdb.init_db()  # ensure sector_dim (and sector_map) exist
    current = pdb.get_current_map()  # {(symbol, exchange): row} for is_current = 1
    candidate_keys = {(c["symbol"], c["exchange"]) for c in candidates}

    inserts: list[dict] = []
    closes: list[tuple[str, str]] = []
    inserted = reclassified = delisted = unchanged = 0

    for c in candidates:
        key = (c["symbol"], c["exchange"])
        cur = current.get(key)
        if cur is None:
            # new listing -> version 1, LISTED, effective from run_date
            inserts.append({
                "symbol": c["symbol"], "exchange": c["exchange"],
                "name": c["name"], "isin": c["isin"],
                "sector": c["sector"], "industry": c["industry"],
                "source": c["source"], "version": 1,
            })
            inserted += 1
        elif all(cur.get(col) == c.get(col) for col in _COMPARE_COLS):
            unchanged += 1  # nothing changed — keep the current version
        else:
            # reclassification -> close old, insert version + 1
            closes.append(key)
            inserts.append({
                "symbol": c["symbol"], "exchange": c["exchange"],
                "name": c["name"], "isin": c["isin"],
                "sector": c["sector"], "industry": c["industry"],
                "source": c["source"], "version": int(cur["version"]) + 1,
            })
            reclassified += 1

    # current LISTED symbols that disappeared -> delist (close, no new row)
    for key, cur in current.items():
        if key not in candidate_keys and cur.get("listed_status") == "LISTED":
            closes.append(key)
            delisted += 1

    # ── persist: ONE transaction for all closes + inserts ──────────────────
    conn = pdb.get_connection()
    try:
        for sym, exch in closes:
            conn.execute(
                "UPDATE sector_dim SET is_current = 0, effective_to = ? "
                "WHERE symbol = ? AND exchange = ? AND is_current = 1",
                (effective_to, sym, exch),
            )
        for row in inserts:
            conn.execute(
                "INSERT INTO sector_dim "
                "(symbol, exchange, name, isin, sector, industry, "
                "effective_from, effective_to, is_current, listed_status, "
                "source, run_date, version, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 1, 'LISTED', ?, ?, ?, ?)",
                (row["symbol"], row["exchange"], row["name"], row["isin"],
                 row["sector"], row["industry"], run_date,
                 row["source"], run_date, row["version"], now),
            )
        conn.commit()
    finally:
        conn.close()

    closed = len(closes)  # reclassified closes + delisting closes

    # ── feed the render cache: current slice into monthly sector_map ──────
    current_after = pdb.get_current_map()
    mapping: dict[str, str | None] = {}
    # NSE preferred on symbol collision (sector_map is keyed by symbol only).
    for (sym, exch), row in current_after.items():
        if exch == "NSE":
            mapping[sym] = row["sector"]
    for (sym, exch), row in current_after.items():
        if exch != "NSE" and sym not in mapping:
            mapping[sym] = row["sector"]
    pdb.save_sector_map(mapping, source="nse")

    return {
        "inserted": inserted,
        "closed": closed,
        "reclassified": reclassified,
        "delisted": delisted,
        "unchanged": unchanged,
        "total_current": len(current_after),
        "run_date": run_date,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    ap = argparse.ArgumentParser(description="Sector dimension SCD2 ETL")
    ap.add_argument("--refresh", action="store_true", help="run the ETL refresh")
    ap.add_argument("--sources", default="nse,bse",
                    help='comma-separated sources: nse, bse (default "nse,bse")')
    ap.add_argument("--run-date", default=None, help="ETL run date YYYY-MM-DD (default today)")
    ap.add_argument("--screener-enrich", action="store_true",
                    help="enrich unmapped sectors from screener.in")
    ap.add_argument("--universe", default=None,
                    help="single NSE index to fetch (default: all INDEX_CSVS)")
    args = ap.parse_args()

    if not args.refresh:
        ap.print_help()
        return 1

    sources = tuple(s.strip() for s in args.sources.split(",") if s.strip())
    stats = refresh(universe=args.universe, sources=sources, run_date=args.run_date,
                    screener_enrich=args.screener_enrich)
    print(f"sector_dim_etl refresh complete ({stats['run_date']}):")
    for k in ("inserted", "closed", "reclassified", "delisted", "unchanged", "total_current"):
        print(f"  {k}: {stats[k]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""preopen.py — NSE's 09:00–09:08 IST call auction: parse, ex-date adjust, card filter.

Pure apart from `fetch_preopen` (one GET through the warmed NSE session, never
raises). No DB, no Streamlit — `preopen_store` persists, `preopen_job` orchestrates,
`desk_pages/pre_open_gaps` renders.

Two facts measured on the live feed (30-Nov-2026) shape this module:
  * `prevClose` is NOT adjusted for corporate actions. TECHM (Bonus 1:1) printed
    −49.8% and INTERARCH (split ₹10→₹2) −79.7%. `adjust` multiplies the previous
    close by `nse_corp_actions` factors BEFORE any gap is ranked or filtered.
  * key=ALL carries `marketCap` as "-"; only key=FO has it. "-" becomes None,
    never 0.

The gap is computed here (IEP / prevClose − 1); NSE's `perChange` is not trusted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open?key={key}"

MIN_GAP_PCT = 2.0            # untested prior — |adjusted gap| for the card
MIN_AUCTION_VALUE_RS = 1e7   # untested prior — ₹1 Cr auction value, unless F&O
BAND_LEVELS = (5.0, 10.0, 20.0)  # untested prior — price-band levels a gap can sit on
BAND_EPS = 0.05              # untested prior — |gap| within this of a band = "at band"


@dataclass(frozen=True)
class AuctionRow:
    symbol: str
    series: str
    prev_close: float | None
    iep: float | None
    gap_pct: float | None
    final_qty: int | None
    auction_value: float | None      # ₹, final_qty × iep
    buy_qty: int | None
    sell_qty: int | None
    mcap: float | None               # ₹; key=FO only
    updated_at: datetime | None      # naive IST


@dataclass(frozen=True)
class AdjustedRow:
    row: AuctionRow
    factor: float | None
    adj_prev_close: float | None
    adj_gap_pct: float | None
    ca_subjects: tuple[str, ...] = field(default=())
    ca_flag: bool = False
    at_band: bool = False


def _f(v) -> float | None:
    if v is None:
        return None
    try:
        x = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return x


def _i(v) -> int | None:
    x = _f(v)
    return None if x is None else int(x)


def _ts(v) -> datetime | None:
    try:
        return datetime.strptime(str(v).strip(), "%d-%b-%Y %H:%M:%S")
    except (TypeError, ValueError):
        return None


def parse_preopen(payload: dict | None) -> list[AuctionRow]:
    """Every item with a symbol. Missing fields stay None."""
    out: list[AuctionRow] = []
    for it in (payload or {}).get("data") or []:
        md = it.get("metadata") or {}
        sym = str(md.get("symbol") or "").strip().upper()
        if not sym:
            continue
        pm = (it.get("detail") or {}).get("preOpenMarket") or {}
        prev = _f(pm.get("prevClose")) or _f(md.get("previousClose"))
        iep = _f(pm.get("IEP")) if pm else None
        if iep is None and pm:
            iep = _f(md.get("iep"))
        iep = iep if iep else None                        # 0 = no auction trade
        qty = _i(pm.get("finalQuantity")) if pm else None
        gap = (iep / prev - 1) * 100 if (iep and prev) else None
        out.append(AuctionRow(
            symbol=sym, series=str(md.get("series") or "").strip(),
            prev_close=prev, iep=iep, gap_pct=gap, final_qty=qty,
            auction_value=(qty * iep) if (qty is not None and iep) else None,
            buy_qty=_i(pm.get("totalBuyQuantity")) if pm else None,
            sell_qty=_i(pm.get("totalSellQuantity")) if pm else None,
            mcap=_f(md.get("marketCap")),
            updated_at=_ts(pm.get("lastUpdateTime")) if pm else None,
        ))
    return out


def fetch_preopen(key: str = "ALL", session=None) -> tuple[list[AuctionRow], str | None]:
    """(rows, error). Never raises; a 403/HTML body is an error, not an empty day."""
    try:
        import nse_shareholding_fetch as _nsf
        session = session or _nsf._new_session()
        r = session.get(PREOPEN_URL.format(key=key), headers=_nsf.HEADERS, timeout=30)
        r.raise_for_status()
        rows = parse_preopen(r.json())
        return (rows, None) if rows else ([], f"pre-open key={key}: no rows")
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"


def _at_band(gap: float | None) -> bool:
    return gap is not None and any(abs(abs(gap) - b) <= BAND_EPS for b in BAND_LEVELS)


def adjust(rows: list[AuctionRow], actions: dict) -> list[AdjustedRow]:
    """Apply ex-date factors (nse_corp_actions.CorpAction by symbol) to prev close."""
    out: list[AdjustedRow] = []
    for r in rows:
        a = actions.get(r.symbol)
        factor = a.factor if a else None
        adj_prev = (r.prev_close * factor) if (r.prev_close and factor) else r.prev_close
        gap = (r.iep / adj_prev - 1) * 100 if (r.iep and adj_prev) else None
        out.append(AdjustedRow(row=r, factor=factor, adj_prev_close=adj_prev, adj_gap_pct=gap,
                               ca_subjects=tuple(a.subjects) if a else (),
                               ca_flag=bool(a and a.flag), at_band=_at_band(gap)))
    return out


def card_filter(rows: list[AdjustedRow], fo: set[str], *, fo_only: bool = False) -> list[AdjustedRow]:
    """EQ, |adjusted gap| ≥ MIN_GAP_PCT, and auction value ≥ ₹1 Cr or in F&O."""
    keep = []
    for a in rows:
        r = a.row
        if r.series != "EQ" or a.adj_gap_pct is None or abs(a.adj_gap_pct) < MIN_GAP_PCT:
            continue
        in_fo = r.symbol in fo
        if fo_only and not in_fo:
            continue
        if in_fo or (r.auction_value or 0) >= MIN_AUCTION_VALUE_RS:
            keep.append(a)
    return keep

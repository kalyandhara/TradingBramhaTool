"""preopen_reasons.py — a reason for each pre-open gap, graded by how much to trust it.

Tiers (badge on the card; see analyses/Pre-Open-Gap-Reasons-Assessment §3):
  T0   EX-DATE         a corporate action on the auction date      certain
  T1   FILED · BUCKET  a material NSE filing inside the window       high
  T1b  DEAL            a bulk/block deal in the previous session     medium
  T2   CLUSTER · Sec   ≥ N names of one canonical sector gapping     medium
                       the same way in the same auction
  NONE                 "No reason on record" — stored, never blank, never invented

A reason ON RECORD is not proof of CAUSE; the card says so. Nothing here is
model-generated. The window is strict: previous session's 15:30 IST close →
the auction's own lastUpdateTime. A filing after the auction on the same IST
day is kept as `later_today`, never as the reason (no look-ahead).

All datetimes are naive IST. The machine runs on US Eastern time, so nothing
here reads the clock.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
CLOSE = time(15, 30)

#: Phase-0 probe 2026-11-29: date-ranged deals exist at historicalOR (the plan's
#: /api/historical/bulk-deals returns HTML).
T1B_ENABLED = True
DEALS_URL = ("https://www.nseindia.com/api/historicalOR/bulk-block-short-deals"
             "?optionType={opt}&from={d}&to={d}")

CLUSTER_MIN_GAP_PCT = 1.0   # untested prior — a name counts toward a cluster at |gap| ≥ this
CLUSTER_MIN_N = 3           # untested prior — at least this many names moving together
CLUSTER_MIN_SHARE = 0.25    # untested prior — and this share of the sector's auctioned names

TIER_ORDER = ("T0", "T1", "T1b", "T2", "NONE")
#: Primary pick: T0 explains the arithmetic, not the move, so it is primary only alone.
_PRIMARY_ORDER = ("T1", "T1b", "T2", "T0")


@dataclass(frozen=True)
class ReasonRow:
    symbol: str
    tier: str
    bucket: str | None
    text: str
    source_ref: str
    url: str | None
    derivation: str
    confidence: str            # certain | high | medium
    later_today: bool = False
    is_primary: bool = False


def _pct(x: float) -> str:
    return f"{'+' if x >= 0 else '−'}{abs(x):.1f}%"


def _parse_when(s: str) -> datetime | None:
    try:
        return datetime.strptime(str(s).strip(), "%d-%b-%Y %H:%M:%S")
    except (TypeError, ValueError):
        return None


def reason_window(trade_date: date, prev_session: date,
                  auction_end: datetime) -> tuple[datetime, datetime]:
    """(previous session 15:30 IST, the auction's lastUpdateTime) — naive IST."""
    return datetime.combine(prev_session, CLOSE), auction_end


def t0_reasons(rows) -> list[ReasonRow]:
    out = []
    for a in rows:
        if not a.ca_flag:
            continue
        subj = "; ".join(a.ca_subjects) or "corporate action"
        raw = a.row.gap_pct
        head = f"Ex-date: {subj}"
        if a.factor is None:
            text = f"{head} — raw {_pct(raw)} — not adjusted" if raw is not None else f"{head} — not adjusted"
        else:
            adj = a.adj_gap_pct
            text = (f"{head} — raw {_pct(raw)} → adjusted {_pct(adj)}"
                    if raw is not None and adj is not None else head)
        out.append(ReasonRow(a.row.symbol, "T0", None, text, f"ca:{a.row.symbol}:{subj}", None,
                             "rule:nse_corp_actions", "certain"))
    return out


def t1_reasons(rows, filings: list[dict], window: tuple[datetime, datetime]) -> list[ReasonRow]:
    """Material filings on these symbols: in-window → reason; after the auction → later_today."""
    import nse_filings_feed as ff
    from filings_watch import filing_key
    syms = {a.row.symbol.strip().upper() for a in rows}
    start, end = window
    # Split by the window BEFORE de-duplicating: material() keeps the first row per
    # (symbol, bucket, category), so on a newest-first feed a same-day refiling would
    # otherwise erase the pre-auction filing that is the actual reason.
    in_win, later = [], []
    for r in filings:
        if str(r.get("symbol", "")).strip().upper() not in syms:
            continue
        t = _parse_when(r.get("when"))
        if t is None:
            continue
        if start <= t <= end:
            in_win.append(r)
        elif t > end and t.date() == end.date():
            later.append(r)
    out = []
    for group, is_later in ((in_win, False), (later, True)):
        for f in ff.material(group):
            out.append(ReasonRow(f["symbol"].strip().upper(), "T1", f["bucket"], f["headline"],
                                 filing_key(f), f.get("pdf") or None, "rule:nse_filings_feed.material",
                                 "high", later_today=is_later))
    return out


def fetch_deals_for(day: date, session=None) -> tuple[list[dict], str | None]:
    """NSE bulk + block deals for one session, normalised. Never raises."""
    if not T1B_ENABLED:
        return [], "T1b disabled"
    deals, errs = [], []
    try:
        import nse_shareholding_fetch as _nsf
        session = session or _nsf._new_session()
        headers = _nsf.HEADERS
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"
    for opt, kind in (("bulk_deals", "BULK"), ("block_deals", "BLOCK")):
        try:
            r = session.get(DEALS_URL.format(opt=opt, d=day.strftime("%d-%m-%Y")),
                            headers=headers, timeout=30)
            r.raise_for_status()
            payload = r.json()
            for x in (payload.get("data") if isinstance(payload, dict) else payload) or []:
                deals.append({"date": x.get("BD_DT_DATE"), "symbol": str(x.get("BD_SYMBOL") or "").strip().upper(),
                              "client": str(x.get("BD_CLIENT_NAME") or "").strip(),
                              "side": str(x.get("BD_BUY_SELL") or "").strip().upper(),
                              "qty": x.get("BD_QTY_TRD"), "price": x.get("BD_TP_WATP"), "deal_type": kind})
        except Exception as e:
            errs.append(f"{kind}: {type(e).__name__}: {e}")
    return deals, ("; ".join(errs) if errs else None)


def t1b_reasons(rows, deals: list[dict]) -> list[ReasonRow]:
    syms = {a.row.symbol for a in rows}
    out = []
    for d in deals:
        sym = str(d.get("symbol") or "").strip().upper()
        if sym not in syms:
            continue
        try:
            qty = f"{int(float(d.get('qty'))):,}"
        except (TypeError, ValueError):
            qty = "—"
        kind = "Bulk" if d.get("deal_type") == "BULK" else "Block"
        price = f" @ ₹{d['price']}" if d.get("price") not in (None, "") else ""
        text = f"{kind} deal {d.get('date')}: {d.get('client')} {d.get('side')} {qty}{price}"
        out.append(ReasonRow(sym, "T1b", None, text,
                             f"deal:{d.get('date')}:{sym}:{d.get('client')}:{d.get('side')}:{d.get('qty')}",
                             None, "rule:nse_bulk_block_deals", "medium"))
    return out


def t2_reasons(all_rows, card_rows, sector_of: dict[str, str | None]) -> list[ReasonRow]:
    """Sector clusters measured from the auction itself. Unmapped sector never clusters."""
    by_sector: dict[str, list] = {}
    for a in all_rows:
        sec = sector_of.get(a.row.symbol)
        if sec and a.row.series == "EQ" and a.adj_gap_pct is not None:
            by_sector.setdefault(sec, []).append(a)
    out = []
    for a in card_rows:
        sec = sector_of.get(a.row.symbol)
        if not sec or a.adj_gap_pct is None or a.adj_gap_pct == 0 or sec not in by_sector:
            continue
        d = 1 if a.adj_gap_pct > 0 else -1
        members = by_sector[sec]
        n_same = sum(1 for m in members if d * m.adj_gap_pct >= CLUSTER_MIN_GAP_PCT)
        n_sector = len(members)
        if n_same >= CLUSTER_MIN_N and n_same / n_sector >= CLUSTER_MIN_SHARE:
            word = "up" if d > 0 else "down"
            day = a.row.updated_at.date().isoformat() if a.row.updated_at else ""
            out.append(ReasonRow(a.row.symbol, "T2", sec, f"Sector cluster: {sec} {n_same}/{n_sector} {word}",
                                 f"cluster:{day}:{sec}:{word}", None, "rule:t2_cluster", "medium"))
    return out


def pick_primary(reasons: list[ReasonRow], card_symbols: list[str]) -> list[ReasonRow]:
    """Every card symbol gets exactly one primary reason; none on record → an explicit NONE row."""
    rank = {t: i for i, t in enumerate(_PRIMARY_ORDER)}
    best: dict[str, int] = {}
    for i, r in enumerate(reasons):
        if r.symbol in card_symbols and not r.later_today and r.tier in rank:
            j = best.get(r.symbol)
            if j is None or rank[r.tier] < rank[reasons[j].tier]:
                best[r.symbol] = i
    out = [replace(r, is_primary=(best.get(r.symbol) == i)) for i, r in enumerate(reasons)]
    for sym in card_symbols:
        if sym not in best:
            out.append(ReasonRow(sym, "NONE", None, "No reason on record", f"none:{sym}", None,
                                 "rule:none", "medium", is_primary=True))
    return out

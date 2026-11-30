"""nse_corp_actions.py — NSE corporate actions on an ex-date, as price factors.

Why this exists: NSE's pre-open feed reports `prevClose` UNADJUSTED. On
30-Nov-2026 TECHM (Bonus 1:1) printed a −49.8% "gap" and INTERARCH (FV split
₹10→₹2) −79.7%; both were ex-date arithmetic, not moves. Any gap list must
multiply the previous close by the factor below before ranking.

`factor` multiplies the PREVIOUS CLOSE:
  * Bonus a:b (a new shares for every b held) → b / (a + b)   (1:1 → 0.5)
  * Face-value split "From Rs X ... To Rs Y"   → Y / X        (10→2 → 0.2)
  * anything else (dividend, rights, AGM, interest …) → None — flagged, not
    adjusted. A dividend's price effect is small and its size is not reliably
    in the subject; a rights issue needs the rights price. Neither is guessed.

Free endpoint, no login: the warmed NSE session from nse_shareholding_fetch.
`fetch_ex_date` never raises — it returns (rows, error).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

CA_URL = ("https://www.nseindia.com/api/corporates-corporateActions"
          "?index=equities&from_date={d}&to_date={d}")

_BONUS = re.compile(r"\bbonus\b\D*(\d+)\s*:\s*(\d+)", re.I)
_SPLIT = re.compile(r"(?:split|sub-?division).*?from\s*(?:rs\.?|₹|re\.?)\s*(\d+(?:\.\d+)?)"
                    r".*?to\s*(?:rs\.?|₹|re\.?)\s*(\d+(?:\.\d+)?)", re.I)


@dataclass(frozen=True)
class CorpAction:
    symbol: str
    subjects: tuple[str, ...]
    factor: float | None     # multiplies the previous close; None = nothing adjustable
    flag: bool               # True for any action on the date


def price_factor(subject: str) -> float | None:
    """Previous-close multiplier for one action subject, or None."""
    s = subject or ""
    m = _BONUS.search(s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return b / (a + b) if a > 0 and b > 0 else None
    m = _SPLIT.search(s)
    if m:
        x, y = float(m.group(1)), float(m.group(2))
        return y / x if x > 0 and y > 0 else None
    return None


def actions_by_symbol(rows: list[dict]) -> dict[str, CorpAction]:
    """Group raw NSE rows by symbol; factors of several actions multiply."""
    subjects: dict[str, list[str]] = {}
    for r in rows or []:
        sym = str(r.get("symbol") or "").strip().upper()
        if sym:
            subjects.setdefault(sym, []).append(str(r.get("subject") or "").strip())
    out: dict[str, CorpAction] = {}
    for sym, subs in subjects.items():
        factor = None
        for f in (price_factor(s) for s in subs):
            if f is not None:
                factor = f if factor is None else factor * f
        out[sym] = CorpAction(sym, tuple(subs), factor, True)
    return out


def fetch_ex_date(day: date, session=None) -> tuple[list[dict], str | None]:
    """Raw NSE corporate-action rows whose ex-date is `day` (an IST date)."""
    try:
        import nse_shareholding_fetch as _nsf
        session = session or _nsf._new_session()
        r = session.get(CA_URL.format(d=day.strftime("%d-%m-%Y")),
                        headers=_nsf.HEADERS, timeout=30)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            return [], f"unexpected payload: {type(data).__name__}"
        return data, None
    except Exception as e:  # never raise: a failed read is reported, not fatal
        return [], f"{type(e).__name__}: {e}"

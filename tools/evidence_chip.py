"""One status chip for what the desk has measured about a panel.

Replaces the prose disclaimers ("Context, not a signal", "A view, not a
signal", "an attention list, not a signal"...) that each panel used to
coin on its own. The chip says the same thing in one uniform, scannable place.

Statuses follow the Scanner Hub confluence-chip colours:
    unmeasured  grey    never backtested on this desk
    null        orange  measured, and showed no edge
    edge        green   measured, and beat the random-entry baseline

Three renderings of the same label:
    evidence_chip       Streamlit markdown badge, for st.caption / st.markdown
    evidence_label      plain text, for copy-to-share cards and emails
    evidence_chip_html  report_style pill, for panels built as raw HTML
"""
from __future__ import annotations

import report_style as rs

# status -> (streamlit badge colour, label, report_style tone)
_STATUS = {
    "unmeasured": ("gray", "Unmeasured", "neutral"),
    "null": ("orange", "Measured · no edge", "warn"),
    "edge": ("green", "Measured · edge", "good"),
}


def evidence_label(status: str, kind: str | None = None, ref: str | None = None) -> str:
    """Plain-text label: `[kind · ]<status>[ · ref]`, e.g. "View · Unmeasured"."""
    if status not in _STATUS:
        raise ValueError(f"unknown evidence status {status!r}; use one of {sorted(_STATUS)}")
    for part in (kind, ref):
        if part and ("[" in part or "]" in part):
            raise ValueError(f"bracket in {part!r} would break the badge markup")
    return " · ".join(p for p in (kind, _STATUS[status][1], ref) if p)


def evidence_chip(status: str, kind: str | None = None, ref: str | None = None) -> str:
    """Streamlit badge markdown, ready to prefix a caption."""
    label = evidence_label(status, kind, ref)
    return f":{_STATUS[status][0]}-badge[{label}]"


def evidence_chip_html(status: str, kind: str | None = None, ref: str | None = None) -> str:
    """HTML pill for panels rendered with unsafe_allow_html."""
    label = evidence_label(status, kind, ref)
    return rs.chip(label, _STATUS[status][2])

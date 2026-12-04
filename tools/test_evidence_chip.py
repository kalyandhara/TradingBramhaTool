"""Tests for evidence_chip — the one status chip that replaces the
"context, not a signal" prose disclaimers across the desk."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evidence_chip import evidence_chip, evidence_chip_html, evidence_label  # noqa: E402


def test_label_per_status():
    assert evidence_label("unmeasured") == "Unmeasured"
    assert evidence_label("null") == "Measured · no edge"
    assert evidence_label("edge") == "Measured · edge"


def test_label_with_kind_and_ref():
    assert evidence_label("unmeasured", "View") == "View · Unmeasured"
    assert evidence_label("null", "Attention lists", "B-67") == \
        "Attention lists · Measured · no edge · B-67"


def test_chip_uses_desk_evidence_colours():
    # Same convention as the Scanner Hub confluence chips:
    # green = measured edge, amber = measured and did not, grey = never measured.
    assert evidence_chip("unmeasured", "View") == ":gray-badge[View · Unmeasured]"
    assert evidence_chip("null").startswith(":orange-badge[")
    assert evidence_chip("edge").startswith(":green-badge[")


def test_html_chip_carries_label_and_tone():
    html = evidence_chip_html("null", "Scanners", "B-19")
    assert "Scanners · Measured · no edge · B-19" in html
    assert 'class="tb-chip"' in html


def test_unknown_status_rejected():
    with pytest.raises(ValueError, match="unknown evidence status"):
        evidence_label("maybe")


@pytest.mark.parametrize("bad", ["a]b", "a[b"])
def test_brackets_rejected_because_they_break_the_badge(bad):
    with pytest.raises(ValueError, match="bracket"):
        evidence_chip("unmeasured", bad)
    with pytest.raises(ValueError, match="bracket"):
        evidence_chip("unmeasured", "View", bad)

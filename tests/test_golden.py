"""Characterization (golden master) tests.

tests/golden/outputs.json is produced by the legacy Perl code itself
(legacy/bin/golden.pl); CI regenerates it with Perl and fails if it differs.
Here the Python port must reproduce every single case.
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from ratings.compat import LegacyMathError, calculate, perl_num

GOLDEN = Path(__file__).parent / "golden"
INPUTS = json.loads((GOLDEN / "inputs.json").read_text(encoding="utf-8"))
OUTPUTS = {o["case"]: o for o in json.loads((GOLDEN / "outputs.json").read_text(encoding="utf-8"))}


def _call(case: dict[str, Any]) -> Any:
    args = {k: case.get(k) for k in ("views", "likes", "dislikes", "age_hours")}
    return calculate(case.get("video_id"), **args)


@pytest.mark.parametrize("case", INPUTS, ids=lambda c: f"{c['case']}-{c.get('video_id')}")
def test_matches_legacy(case: dict[str, Any]) -> None:
    expected = OUTPUTS[case["case"]]
    if "error" in expected:
        with pytest.raises(LegacyMathError) as error:
            _call(case)
        assert str(error.value) == expected["error"]
        return
    result = _call(case)
    assert result.rating == expected["rating"]
    assert result.tier == expected["tier"]
    assert result.video_id == expected["video_id"]


def test_golden_covers_every_tier_and_quirk() -> None:
    tiers = {o.get("tier", "error") for o in OUTPUTS.values()}
    assert tiers == {"hot", "warm", "cold", "error"}
    assert len(INPUTS) > 1000


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 0.0),
        ("1,234", 1.0),
        ("12abc", 12.0),
        ("  42 ", 42.0),
        ("\t7", 7.0),
        ("1e3", 1000.0),
        ("1e", 1.0),
        (".5", 0.5),
        ("5.", 5.0),
        ("+3", 3.0),
        ("-3", -3.0),
        ("0x1A", 0.0),
        ("abc", 0.0),
        ("", 0.0),
        (7, 7.0),
    ],
)
def test_perl_numification(raw: object, expected: float) -> None:
    assert perl_num(raw) == expected


def test_perl_special_values() -> None:
    assert math.isinf(perl_num("Inf"))
    assert math.isnan(perl_num("nan"))

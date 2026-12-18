"""Port of legacy/lib/Rating.pm, bit for bit.

The goal is not a nicer formula but the same numbers: partners sort their
feeds by this rating. Every Perl behaviour that affects the result is
reproduced on purpose and marked LEGACY. The golden master tests
(tests/test_golden.py) check this against the output of the Perl code itself.
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

Tier = Literal["hot", "warm", "cold"]

# The numeric prefix Perl takes from a string in numeric context:
# "1,234" -> 1, "12abc" -> 12, "  42" -> 42, "1e3" -> 1000, "0x1A" -> 0, "abc" -> 0.
_PERL_NUMBER = re.compile(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")
_PERL_SPECIAL = re.compile(r"\s*([+-]?)(inf(?:inity)?|nan)", re.IGNORECASE)


def perl_num(value: object) -> float:
    """`$v + 0` under `no warnings 'numeric'`."""
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    text = str(value)
    if special := _PERL_SPECIAL.match(text):
        return float(special.group(1) + special.group(2))
    match = _PERL_NUMBER.match(text)
    return float(match.group(1)) if match else 0.0


class LegacyMathError(ValueError):
    """Perl dies with "Can't take log of N" for views <= -1; so do we."""


@dataclass(frozen=True)
class Rating:
    video_id: str | None
    rating: float
    tier: Tier


def _perl_log(x: float) -> float:
    if x <= 0:
        shown = int(x) if x == int(x) else x
        raise LegacyMathError(f"Can't take log of {shown}")
    return math.log(x)


def calculate(
    video_id: str | None,
    views: object = None,
    likes: object = None,
    dislikes: object = None,
    age_hours: float | None = None,
) -> Rating:
    v = perl_num(views)
    li = perl_num(likes)
    d = perl_num(dislikes)
    age = age_hours if age_hours is not None else 0  # LEGACY: `// 0`
    age = max(age, 0)

    li = min(li, v)  # LEGACY: "bots" - likes capped at views
    weight = 2 if d > li else 1  # LEGACY: ticket #4471, dislikes count double

    raw = (li - d * weight) / (v or 1)  # LEGACY: `$views || 1`
    # LEGACY: log(x)/log(10) as in Perl, not log10(x). On the 1026 golden cases
    # they agree, but they are not guaranteed to agree in the last bit, and the
    # truncation below would turn such a bit into a 0.01 difference.
    score = raw * _perl_log(v + 1) / math.log(10)
    if age < 6:
        score *= 1.5  # LEGACY: "fresh" boost

    decayed = score / (age + 2) ** 1.5 * 100
    rating = int(decayed * 100) / 100  # LEGACY: truncation toward zero, not rounding

    # LEGACY: case-sensitive prefix, applied before the tier
    if (video_id if video_id is not None else "").startswith("promo_") and rating < 3:
        rating = 3

    tier: Tier = "hot" if rating >= 5 else "warm" if rating >= 1 else "cold"
    return Rating(video_id=video_id, rating=float(f"{rating:.2f}"), tier=tier)

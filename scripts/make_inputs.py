"""Inputs for the golden master (characterization) tests.

Hand-picked edge cases plus a deterministic random sample. The point is to
cover every branch and every odd input the legacy code may see in production,
not only the ones somebody thought of.

    python scripts/make_inputs.py > tests/golden/inputs.json
"""

import json
import random

EDGE_CASES = [
    # zeros and missing values
    {"video_id": "v_zero", "views": 0, "likes": 0, "dislikes": 0, "age_hours": 0},
    {"video_id": "v_null_likes", "views": 100, "likes": None, "dislikes": 2, "age_hours": 10},
    {"video_id": "v_missing", "views": 50},
    {"video_id": None, "views": 10, "likes": 5, "dislikes": 0, "age_hours": 1},
    # counts stored as text by the old CSV import
    {"video_id": "v_comma", "views": "1,234", "likes": "1,000", "dislikes": "5", "age_hours": 3},
    {"video_id": "v_spaces", "views": "  250 ", "likes": "\t40", "dislikes": "", "age_hours": 7},
    {"video_id": "v_suffix", "views": "12abc", "likes": "3x", "dislikes": "1", "age_hours": 2},
    {"video_id": "v_text", "views": "many", "likes": "some", "dislikes": "none", "age_hours": 5},
    {"video_id": "v_float_str", "views": "99.9", "likes": "10.5", "dislikes": ".5", "age_hours": 4},
    {"video_id": "v_exp", "views": "1e3", "likes": "2E2", "dislikes": "1e", "age_hours": 8},
    {"video_id": "v_hex", "views": "0x1A", "likes": "0", "dislikes": "0", "age_hours": 1},
    {"video_id": "v_signed", "views": "+500", "likes": "+20", "dislikes": "-3", "age_hours": 12},
    # the "bots" rule: more likes than views
    {"video_id": "v_bots", "views": 10, "likes": 500, "dislikes": 0, "age_hours": 1},
    # ticket #4471: dislikes outweigh likes
    {"video_id": "v_spiral", "views": 1000, "likes": 10, "dislikes": 11, "age_hours": 3},
    {"video_id": "v_equal", "views": 1000, "likes": 10, "dislikes": 10, "age_hours": 3},
    # the 6-hour boost boundary
    {"video_id": "v_age_5_99", "views": 5000, "likes": 900, "dislikes": 10, "age_hours": 5.99},
    {"video_id": "v_age_6", "views": 5000, "likes": 900, "dislikes": 10, "age_hours": 6},
    {"video_id": "v_age_negative", "views": 5000, "likes": 900, "dislikes": 10, "age_hours": -4},
    {
        "video_id": "v_age_old",
        "views": 5000000,
        "likes": 900000,
        "dislikes": 100,
        "age_hours": 24 * 365,
    },
    # promo floor
    {"video_id": "promo_launch", "views": 10, "likes": 0, "dislikes": 9, "age_hours": 100},
    {"video_id": "promo_hot", "views": 100000, "likes": 90000, "dislikes": 0, "age_hours": 0},
    {"video_id": "PROMO_upper", "views": 10, "likes": 0, "dislikes": 9, "age_hours": 100},
    {"video_id": "xpromo_", "views": 10, "likes": 0, "dislikes": 9, "age_hours": 100},
    # negative counts: log of a non-positive number dies in Perl
    {"video_id": "v_neg_views", "views": -1, "likes": 0, "dislikes": 0, "age_hours": 1},
    {"video_id": "v_neg_views_str", "views": "-5", "likes": 0, "dislikes": 0, "age_hours": 1},
    {"video_id": "v_neg_views_small", "views": -0.5, "likes": 0, "dislikes": 0, "age_hours": 1},
    # truncation, not rounding
    {"video_id": "v_trunc_neg", "views": 3, "likes": 0, "dislikes": 3, "age_hours": 0},
    {"video_id": "v_big", "views": 2**40, "likes": 2**39, "dislikes": 2**30, "age_hours": 0},
]


def random_cases(n: int, seed: int = 20141201) -> list[dict[str, object]]:
    rng = random.Random(seed)
    cases = []
    for i in range(n):
        views = int(10 ** rng.uniform(0, 7))
        likes = int(views * rng.uniform(0, 0.3))
        dislikes = int(views * rng.uniform(0, 0.05) * rng.choice([1, 1, 1, 5]))
        age = rng.choice([rng.randint(0, 12), rng.randint(0, 24 * 30), rng.uniform(0, 48)])
        case: dict[str, object] = {
            "video_id": rng.choice(["vid", "vid", "vid", "promo"]) + f"_{i}",
            "views": views,
            "likes": likes,
            "dislikes": dislikes,
            "age_hours": round(age, 3) if isinstance(age, float) else age,
        }
        # a share of rows come as strings, some with thousands separators
        if rng.random() < 0.15:
            case["views"] = f"{views:,}" if rng.random() < 0.5 else str(views)
        if rng.random() < 0.05:
            case["likes"] = None
        cases.append(case)
    return cases


def main() -> None:
    cases = EDGE_CASES + random_cases(1000)
    for n, case in enumerate(cases):
        case["case"] = n
    print(json.dumps(cases, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

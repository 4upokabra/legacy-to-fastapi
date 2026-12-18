import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from ratings.compat import LegacyMathError, Rating, calculate
from ratings.repository import Repository, VideoRow


def rate(row: VideoRow) -> Rating:
    return calculate(row.id, row.views, row.likes, row.dislikes, row.age_hours)


def to_body(rating: Rating) -> dict[str, Any]:
    return {"video_id": rating.video_id, "rating": rating.rating, "tier": rating.tier}


@dataclass(frozen=True)
class Answer:
    """What GET /rating/{id} returns: kept as data, so the shadow comparator
    can compare it with the legacy answer before it becomes an HTTP response."""

    status: int
    body: dict[str, Any]


async def answer_for(repo: Repository, video_id: str, as_of: datetime) -> Answer:
    row = await repo.get_video(video_id, as_of)
    if row is None:
        return Answer(404, {"error": "not found"})
    try:
        return Answer(200, to_body(rate(row)))
    except LegacyMathError as exc:
        # Perl dies here and Mojolicious answers 500. We answer 422: a known,
        # documented difference (see docs/MIGRATION.md), not a crash.
        return Answer(422, {"error": str(exc)})


@dataclass(frozen=True)
class RecalcResult:
    updated: int
    skipped: int


async def recalculate(repo: Repository, as_of: datetime, dual_write: bool) -> RecalcResult:
    ratings: list[Rating] = []
    skipped = 0
    for row in await repo.all_videos(as_of):
        try:
            ratings.append(rate(row))
        except LegacyMathError:
            skipped += 1  # the legacy job skips these rows too (eval { } in Perl)
    await repo.save_ratings(ratings, as_of, dual_write)
    return RecalcResult(updated=len(ratings), skipped=skipped)


Verdict = Literal["match", "known", "mismatch"]


def compare(legacy_status: int, legacy_body: Any, new: Answer) -> Verdict:
    """Equal by meaning, not by bytes: Perl prints 3 where Python prints 3.0."""
    if legacy_status == 500 and new.status == 422:
        return "known"  # documented difference: the legacy app dies on negative views
    if legacy_status != new.status:
        return "mismatch"
    if new.status != 200:
        return "match"
    if not isinstance(legacy_body, dict):
        return "mismatch"
    same = bool(
        legacy_body.get("video_id") == new.body["video_id"]
        and legacy_body.get("tier") == new.body["tier"]
        and float(legacy_body.get("rating", "nan")) == new.body["rating"]
    )
    return "match" if same else "mismatch"


def mismatch_record(
    video_id: str, as_of: datetime, legacy_status: int, legacy_body: Any, new: Answer
) -> dict[str, Any]:
    return {
        "video_id": video_id,
        "as_of": as_of,
        "legacy_status": legacy_status,
        "new_status": new.status,
        "legacy_body": json.dumps(legacy_body, ensure_ascii=False),
        "new_body": json.dumps(new.body, ensure_ascii=False),
    }

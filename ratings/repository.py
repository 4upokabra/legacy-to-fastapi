from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import asyncpg

from ratings.compat import Rating

# Exactly the expression the Perl app uses: the same age in whole hours on both sides.
AGE_HOURS = "floor(extract(epoch from ($1::timestamptz - published_at)) / 3600)"


@dataclass(frozen=True)
class VideoRow:
    id: str
    views: str | None
    likes: int | None
    dislikes: int | None
    age_hours: float


def perl_str(value: float) -> str:
    """How Perl stringifies a number (%.15g): 3.0 -> '3', 2.9 -> '2.9'."""
    return format(value, ".15g")


class Repository(Protocol):
    async def get_video(self, video_id: str, as_of: datetime) -> VideoRow | None: ...

    async def all_videos(self, as_of: datetime) -> list[VideoRow]: ...

    async def save_ratings(
        self, ratings: list[Rating], as_of: datetime, dual_write: bool
    ) -> None: ...

    async def record_shadow(self, verdict: str, mismatch: dict[str, Any] | None) -> None: ...


def _row(record: asyncpg.Record) -> VideoRow:
    return VideoRow(
        id=record["id"],
        views=record["views"],
        likes=record["likes"],
        dislikes=record["dislikes"],
        age_hours=float(record["age_hours"]),
    )


class PgRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get_video(self, video_id: str, as_of: datetime) -> VideoRow | None:
        record = await self._pool.fetchrow(
            f"SELECT id, views, likes, dislikes, {AGE_HOURS} AS age_hours "
            "FROM videos WHERE id = $2",
            as_of,
            video_id,
        )
        return _row(record) if record else None

    async def all_videos(self, as_of: datetime) -> list[VideoRow]:
        records = await self._pool.fetch(
            f"SELECT id, views, likes, dislikes, {AGE_HOURS} AS age_hours FROM videos ORDER BY id",
            as_of,
        )
        return [_row(r) for r in records]

    async def save_ratings(self, ratings: list[Rating], as_of: datetime, dual_write: bool) -> None:
        # Both schemas live in one Postgres, so the dual write is one transaction:
        # either both tables get the new numbers or neither does.
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.executemany(
                """
                INSERT INTO ratings (video_id, score, tier, as_of, computed_at)
                VALUES ($1, $2, $3, $4, now())
                ON CONFLICT (video_id) DO UPDATE
                SET score = EXCLUDED.score, tier = EXCLUDED.tier,
                    as_of = EXCLUDED.as_of, computed_at = now()
                """,
                [(r.video_id, r.rating, r.tier, as_of) for r in ratings],
            )
            if dual_write:
                await conn.executemany(
                    """
                    INSERT INTO legacy_ratings (video_id, rating, tier, updated_at)
                    VALUES ($1, $2, $3, now())
                    ON CONFLICT (video_id) DO UPDATE
                    SET rating = EXCLUDED.rating, tier = EXCLUDED.tier, updated_at = now()
                    """,
                    [(r.video_id, perl_str(r.rating), r.tier) for r in ratings],
                )

    async def record_shadow(self, verdict: str, mismatch: dict[str, Any] | None) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """
                INSERT INTO shadow_checks (day, checked, mismatch, known)
                VALUES (current_date, 1, $1, $2)
                ON CONFLICT (day) DO UPDATE SET checked = shadow_checks.checked + 1,
                    mismatch = shadow_checks.mismatch + EXCLUDED.mismatch,
                    known = shadow_checks.known + EXCLUDED.known
                """,
                int(verdict == "mismatch"),
                int(verdict == "known"),
            )
            if mismatch:
                await conn.execute(
                    """
                    INSERT INTO shadow_mismatches
                        (video_id, as_of, legacy_status, new_status, legacy_body, new_body)
                    VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb)
                    """,
                    mismatch["video_id"],
                    mismatch["as_of"],
                    mismatch["legacy_status"],
                    mismatch["new_status"],
                    mismatch["legacy_body"],
                    mismatch["new_body"],
                )

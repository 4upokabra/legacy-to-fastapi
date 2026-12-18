"""Repository against a real Postgres with the legacy schema (CI service)."""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from ratings.db import create_pool, migrate
from ratings.repository import PgRepository
from ratings.service import recalculate

DSN = os.getenv("DATABASE_URL", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not DSN, reason="DATABASE_URL is not set"),
]

AS_OF = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    await migrate(DSN)
    pool = await create_pool(DSN)
    await pool.execute("TRUNCATE videos, legacy_ratings, ratings, shadow_checks, shadow_mismatches")
    published = (AS_OF - timedelta(hours=3, minutes=40)).replace(tzinfo=None)
    await pool.executemany(
        "INSERT INTO videos (id, views, likes, dislikes, published_at) VALUES ($1, $2, $3, $4, $5)",
        [
            ("v1", "1,234", 1000, 5, published),
            ("promo_x", "10", 0, 9, published - timedelta(hours=97)),
            ("broken", "-5", 0, 0, published),
        ],
    )
    yield pool
    await pool.close()


async def test_age_is_measured_in_whole_hours_like_legacy(pool: asyncpg.Pool) -> None:
    row = await PgRepository(pool).get_video("v1", AS_OF)
    assert row is not None
    assert row.age_hours == 3  # 3 h 40 min -> floor


async def test_dual_write_keeps_both_schemas_identical(pool: asyncpg.Pool) -> None:
    repo = PgRepository(pool)

    result = await recalculate(repo, AS_OF, dual_write=True)

    assert (result.updated, result.skipped) == (2, 1)
    new = {
        r["video_id"]: (r["score"], r["tier"]) for r in await pool.fetch("SELECT * FROM ratings")
    }
    legacy = {
        r["video_id"]: (r["rating"], r["tier"])
        for r in await pool.fetch("SELECT * FROM legacy_ratings")
    }
    assert set(new) == set(legacy) == {"v1", "promo_x"}
    assert legacy["promo_x"] == ("3", "warm")  # Perl's formatting in the legacy table
    for video_id, (score, tier) in new.items():
        assert float(legacy[video_id][0]) == float(score)
        assert legacy[video_id][1] == tier


async def test_without_dual_write_the_legacy_table_is_untouched(pool: asyncpg.Pool) -> None:
    await recalculate(PgRepository(pool), AS_OF, dual_write=False)
    assert await pool.fetchval("SELECT count(*) FROM legacy_ratings") == 0
    assert await pool.fetchval("SELECT count(*) FROM ratings") == 2


async def test_shadow_counters(pool: asyncpg.Pool) -> None:
    repo = PgRepository(pool)
    await repo.record_shadow("match", None)
    await repo.record_shadow("known", None)
    await repo.record_shadow(
        "mismatch",
        {"video_id": "v1", "as_of": AS_OF, "legacy_status": 200, "new_status": 200,
         "legacy_body": '{"rating": 1}', "new_body": '{"rating": 2}'},
    )  # fmt: skip
    row = await pool.fetchrow("SELECT checked, mismatch, known FROM shadow_checks")
    assert tuple(row) == (3, 1, 1)
    assert await pool.fetchval("SELECT count(*) FROM shadow_mismatches") == 1

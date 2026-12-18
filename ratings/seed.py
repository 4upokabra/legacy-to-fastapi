"""Fill the legacy `videos` table with production-like data, quirks included:
counts with thousands separators, missing likes, a few broken negative rows.

    python -m ratings.seed   (uses RATINGS_DATABASE_URL)
"""

import asyncio
import random
from datetime import UTC, datetime, timedelta

import asyncpg

from ratings.config import get_settings


def generate(n: int = 2000, seed: int = 7) -> list[tuple[object, ...]]:
    rng = random.Random(seed)
    now = datetime.now(UTC).replace(tzinfo=None)
    rows: list[tuple[object, ...]] = []
    for i in range(n):
        views = int(10 ** rng.uniform(0, 6.5))
        likes = int(views * rng.uniform(0, 0.3))
        dislikes = int(views * rng.uniform(0, 0.05) * rng.choice([1, 1, 1, 5]))
        views_text = f"{views:,}" if rng.random() < 0.1 else str(views)
        if rng.random() < 0.01:
            views_text = f"-{rng.randint(1, 50)}"  # broken rows from an old import
        video_id = ("promo_" if rng.random() < 0.05 else "video_") + f"{i:05d}"
        published = now - timedelta(hours=rng.uniform(0, 24 * 60))
        likes_value = None if rng.random() < 0.05 else likes
        rows.append((video_id, f"Video {i}", views_text, likes_value, dislikes, published))
    return rows


async def main() -> None:
    conn = await asyncpg.connect(get_settings().database_url)
    try:
        await conn.execute("TRUNCATE videos, legacy_ratings")
        await conn.copy_records_to_table(
            "videos",
            records=generate(),
            columns=["id", "title", "views", "likes", "dislikes", "published_at"],
        )
        print(await conn.fetchval("SELECT count(*) FROM videos"), "videos")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())

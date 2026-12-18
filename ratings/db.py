import asyncio
import logging
from importlib import resources

import asyncpg

log = logging.getLogger("db")
MIGRATION_LOCK = 4_471_2015


async def migrate(dsn: str, attempts: int = 30) -> None:
    for attempt in range(1, attempts + 1):
        try:
            conn = await asyncpg.connect(dsn)
            break
        except (OSError, asyncpg.CannotConnectNowError):
            if attempt == attempts:
                raise
            log.info("waiting for Postgres (%d/%d)", attempt, attempts)
            await asyncio.sleep(1)
    try:
        await conn.execute("SELECT pg_advisory_lock($1)", MIGRATION_LOCK)
        for file in sorted(resources.files("ratings.sql").iterdir(), key=lambda f: f.name):
            if file.name.endswith(".sql"):
                await conn.execute(file.read_text(encoding="utf-8"))
    finally:
        await conn.close()


async def create_pool(dsn: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(dsn, min_size=1, max_size=10)

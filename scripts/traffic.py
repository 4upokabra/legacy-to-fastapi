"""Read traffic through nginx: who answered (X-Route) and with what status.

python scripts/traffic.py --requests 3000 --out results/shadow-traffic.json
"""

import argparse
import asyncio
import json
import os
import random
from collections import Counter
from pathlib import Path

import asyncpg
import httpx


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8080")
    parser.add_argument("--requests", type=int, default=2000)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    dsn = os.environ.get(
        "RATINGS_DATABASE_URL", "postgresql://ratings:ratings@localhost:5432/ratings"
    )
    conn = await asyncpg.connect(dsn)
    ids = [r["id"] for r in await conn.fetch("SELECT id FROM videos")]
    await conn.close()
    rng = random.Random(1)
    # 2% of requests ask for videos that do not exist: 404 must match too
    targets = [
        rng.choice(ids) if rng.random() > 0.02 else f"missing_{i}" for i in range(args.requests)
    ]

    routes: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    queue: asyncio.Queue[str] = asyncio.Queue()
    for target in targets:
        queue.put_nowait(target)

    async def worker(client: httpx.AsyncClient) -> None:
        while not queue.empty():
            video_id = queue.get_nowait()
            try:
                response = await client.get(f"/rating/{video_id}")
            except httpx.HTTPError:
                statuses["transport_error"] += 1
                continue
            routes[response.headers.get("x-route", "none")] += 1
            statuses[str(response.status_code)] += 1

    async with httpx.AsyncClient(base_url=args.base, timeout=10) as client:
        await asyncio.gather(*(worker(client) for _ in range(args.concurrency)))

    result = {"requests": args.requests, "by_route": dict(routes), "by_status": dict(statuses)}
    print(json.dumps(result))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

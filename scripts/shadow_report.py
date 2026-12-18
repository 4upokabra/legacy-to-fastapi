"""Shadow mode summary: how many requests were compared and what differed.

python scripts/shadow_report.py > results/shadow-report.md
"""

import asyncio
import json
import os

import asyncpg


async def main() -> None:
    dsn = os.environ.get(
        "RATINGS_DATABASE_URL", "postgresql://ratings:ratings@localhost:5432/ratings"
    )
    conn = await asyncpg.connect(dsn)
    try:
        totals = await conn.fetchrow(
            "SELECT coalesce(sum(checked), 0) AS checked, coalesce(sum(mismatch), 0) AS mismatch,"
            " coalesce(sum(known), 0) AS known FROM shadow_checks"
        )
        examples = await conn.fetch(
            "SELECT video_id, legacy_status, new_status, legacy_body, new_body"
            " FROM shadow_mismatches ORDER BY id DESC LIMIT 10"
        )
    finally:
        await conn.close()
    checked, mismatch, known = totals["checked"], totals["mismatch"], totals["known"]
    print("| Сравнено запросов | Совпало | Известные отличия | Расхождения |")
    print("|---|---|---|---|")
    print(f"| {checked} | {checked - mismatch - known} | {known} | {mismatch} |")
    if examples:
        print("\nПоследние расхождения:\n")
        for row in examples:
            print(
                f"- `{row['video_id']}`: legacy {row['legacy_status']} "
                f"{json.loads(row['legacy_body'])} vs new {row['new_status']} "
                f"{json.loads(row['new_body'])}"
            )


if __name__ == "__main__":
    asyncio.run(main())

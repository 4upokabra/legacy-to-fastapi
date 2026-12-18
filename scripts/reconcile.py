"""Row-by-row comparison of legacy_ratings (Perl job) and ratings (new service).

Exit code 1 if anything differs: missing rows on either side, a different
rating or tier. Run after both recalculations with the same as_of.

    python scripts/reconcile.py --out results/reconcile.json
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import asyncpg

DIFF_SQL = """
SELECT coalesce(l.video_id, r.video_id) AS video_id,
       l.rating AS legacy_rating, l.tier AS legacy_tier,
       r.score::text AS new_score, r.tier::text AS new_tier,
       CASE WHEN r.video_id IS NULL THEN 'only_in_legacy'
            WHEN l.video_id IS NULL THEN 'only_in_new'
            ELSE 'different' END AS kind
FROM legacy_ratings l
FULL OUTER JOIN ratings r ON r.video_id = l.video_id
WHERE l.video_id IS NULL OR r.video_id IS NULL
   OR l.rating::numeric <> r.score OR l.tier <> r.tier::text
ORDER BY 1
"""


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    dsn = os.environ.get(
        "RATINGS_DATABASE_URL", "postgresql://ratings:ratings@localhost:5432/ratings"
    )
    conn = await asyncpg.connect(dsn)
    try:
        legacy = await conn.fetchval("SELECT count(*) FROM legacy_ratings")
        new = await conn.fetchval("SELECT count(*) FROM ratings")
        diffs = [dict(r) for r in await conn.fetch(DIFF_SQL)]
    finally:
        await conn.close()
    report = {
        "legacy_rows": legacy,
        "new_rows": new,
        "differences": len(diffs),
        "examples": diffs[:20],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

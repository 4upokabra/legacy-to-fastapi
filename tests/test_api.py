from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from ratings.compat import Rating
from ratings.config import Settings
from ratings.main import Deps, create_app
from ratings.repository import VideoRow, perl_str

LEGACY = "http://legacy.test"


class MemoryRepo:
    def __init__(self, rows: list[VideoRow]) -> None:
        self.rows = {r.id: r for r in rows}
        self.ratings: dict[str, Rating] = {}
        self.legacy_ratings: dict[str, tuple[str, str]] = {}
        self.shadow: list[tuple[str, dict[str, Any] | None]] = []

    async def get_video(self, video_id: str, as_of: datetime) -> VideoRow | None:
        return self.rows.get(video_id)

    async def all_videos(self, as_of: datetime) -> list[VideoRow]:
        return list(self.rows.values())

    async def save_ratings(self, ratings: list[Rating], as_of: datetime, dual_write: bool) -> None:
        for r in ratings:
            assert r.video_id is not None
            self.ratings[r.video_id] = r
            if dual_write:
                self.legacy_ratings[r.video_id] = (perl_str(r.rating), r.tier)

    async def record_shadow(self, verdict: str, mismatch: dict[str, Any] | None) -> None:
        self.shadow.append((verdict, mismatch))


ROWS = [
    VideoRow("v1", "1,234", 1000, 5, 3),  # legacy reads views as 1
    VideoRow("promo_x", "10", 0, 9, 100),
    VideoRow("broken", "-5", 0, 0, 1),
]


@pytest.fixture
def repo() -> MemoryRepo:
    return MemoryRepo(ROWS)


async def make_client(
    repo: MemoryRepo, dual_write: bool = False
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(legacy_url=LEGACY, dual_write=dual_write)
    legacy = httpx.AsyncClient(base_url=LEGACY)
    app = create_app(settings, Deps(settings=settings, repo=repo, legacy=legacy))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        yield client
    await legacy.aclose()


@pytest.fixture
async def client(repo: MemoryRepo) -> AsyncIterator[httpx.AsyncClient]:
    async for c in make_client(repo):
        yield c


async def test_rating_reproduces_legacy_quirks(client: httpx.AsyncClient) -> None:
    response = await client.get("/rating/v1")
    assert response.status_code == 200
    assert response.headers["X-Served-By"] == "new"
    assert response.json() == {"video_id": "v1", "rating": -36.34, "tier": "cold"}

    promo = (await client.get("/rating/promo_x")).json()
    assert promo["rating"] == 3.0


async def test_unknown_video_and_broken_row(client: httpx.AsyncClient) -> None:
    assert (await client.get("/rating/nope")).status_code == 404
    broken = await client.get("/rating/broken")
    assert broken.status_code == 422  # legacy: 500
    assert broken.json() == {"error": "Can't take log of -4"}


@respx.mock
async def test_shadow_records_matches_and_mismatches(
    client: httpx.AsyncClient, repo: MemoryRepo
) -> None:
    as_of = datetime(2026, 12, 1, tzinfo=UTC).isoformat()
    respx.route(method="GET", host="legacy.test", path="/rating/v1").respond(
        200, json={"video_id": "v1", "rating": -36.34, "tier": "cold"}
    )
    respx.route(method="GET", host="legacy.test", path="/rating/promo_x").respond(
        200,
        json={"video_id": "promo_x", "rating": 3, "tier": "warm"},  # Perl prints 3, not 3.0
    )
    respx.route(method="GET", host="legacy.test", path="/rating/broken").respond(
        500, text="Internal Server Error"
    )

    for video in ("v1", "promo_x", "broken"):
        await client.get(f"/rating/{video}", params={"as_of": as_of}, headers={"X-Shadow": "1"})
    # Perl's 3 equals Python's 3.0; legacy 500 vs new 422 is the documented difference
    assert repo.shadow == [("match", None), ("match", None), ("known", None)]

    respx.route(method="GET", host="legacy.test", path="/rating/v1").respond(
        200, json={"video_id": "v1", "rating": -36.35, "tier": "cold"}
    )
    await client.get("/rating/v1", params={"as_of": as_of}, headers={"X-Shadow": "1"})
    verdict, mismatch = repo.shadow[-1]
    assert verdict == "mismatch"
    assert mismatch is not None
    assert mismatch["video_id"] == "v1"
    assert '"rating": -36.35' in mismatch["legacy_body"]


async def test_no_shadow_call_without_the_header(
    client: httpx.AsyncClient, repo: MemoryRepo
) -> None:
    with respx.mock(assert_all_called=False) as router:
        route = router.route(method="GET", host="legacy.test", path="/rating/v1")
        await client.get("/rating/v1")
    assert not route.called
    assert repo.shadow == []


@pytest.mark.parametrize("dual_write", [False, True])
async def test_recalculate_and_dual_write(repo: MemoryRepo, dual_write: bool) -> None:
    async for client in make_client(repo, dual_write=dual_write):
        body = (await client.post("/ratings/recalculate")).json()

    assert body["updated"] == 2
    assert body["skipped"] == 1  # "broken" is skipped, as the legacy job does
    assert set(repo.ratings) == {"v1", "promo_x"}
    if dual_write:
        # the legacy table gets Perl's formatting: '3', not '3.0'
        assert repo.legacy_ratings == {"v1": ("-36.34", "cold"), "promo_x": ("3", "warm")}
    else:
        assert repo.legacy_ratings == {}

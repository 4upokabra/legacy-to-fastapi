import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from ratings.config import Settings, get_settings
from ratings.db import create_pool, migrate
from ratings.repository import PgRepository, Repository
from ratings.service import Answer, answer_for, compare, mismatch_record, recalculate

log = logging.getLogger("ratings")

SHADOW = Counter("shadow_checks_total", "Shadow comparisons with the legacy service", ["result"])
SERVED = Counter("ratings_requests_total", "Requests served by the new service", ["status"])


@dataclass
class Deps:
    settings: Settings
    repo: Repository
    legacy: httpx.AsyncClient


def get_deps(request: Request) -> Deps:
    deps: Deps = request.app.state.deps
    return deps


D = Annotated[Deps, Depends(get_deps)]
AsOf = Annotated[
    datetime | None,
    Query(
        description="Moment to measure the video's age at; default now. Makes answers reproducible."
    ),
]


def respond(answer: Answer) -> JSONResponse:
    SERVED.labels(str(answer.status)).inc()
    return JSONResponse(answer.body, status_code=answer.status, headers={"X-Served-By": "new"})


async def shadow_compare(deps: Deps, video_id: str, as_of: datetime, new: Answer) -> None:
    """Ask the legacy service the same question at the same as_of and record
    any difference. Runs only for mirrored requests: nobody waits for it."""
    try:
        response = await deps.legacy.get(f"/rating/{video_id}", params={"as_of": as_of.isoformat()})
        legacy_status = response.status_code
        legacy_body: Any = (
            response.json() if "json" in response.headers.get("content-type", "") else response.text
        )
    except httpx.HTTPError as exc:
        SHADOW.labels("legacy_error").inc()
        log.warning("shadow: legacy request failed: %s", exc)
        return
    verdict = compare(legacy_status, legacy_body, new)
    SHADOW.labels(verdict).inc()
    record = None
    if verdict == "mismatch":
        log.warning("shadow mismatch for %s: legacy %s %s, new %s %s",
                    video_id, legacy_status, legacy_body, new.status, new.body)  # fmt: skip
        record = mismatch_record(video_id, as_of, legacy_status, legacy_body, new)
    await deps.repo.record_shadow(verdict, record)


async def get_rating(video_id: str, request: Request, deps: D, as_of: AsOf = None) -> Response:
    moment = as_of or datetime.now(UTC)
    answer = await answer_for(deps.repo, video_id, moment)
    if request.headers.get("x-shadow") == "1":
        await shadow_compare(deps, video_id, moment, answer)
    return respond(answer)


async def post_recalculate(deps: D, as_of: AsOf = None) -> dict[str, Any]:
    moment = as_of or datetime.now(UTC)
    result = await recalculate(deps.repo, moment, deps.settings.dual_write)
    return {
        "updated": result.updated,
        "skipped": result.skipped,
        "dual_write": deps.settings.dual_write,
        "as_of": moment.isoformat(),
    }


async def health() -> dict[str, str]:
    return {"status": "ok"}


def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def create_app(settings: Settings | None = None, deps: Deps | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if deps is not None:
            app.state.deps = deps
            yield
            return
        await migrate(settings.database_url)
        pool = await create_pool(settings.database_url)
        legacy = httpx.AsyncClient(base_url=settings.legacy_url, timeout=5.0)
        app.state.deps = Deps(settings=settings, repo=PgRepository(pool), legacy=legacy)
        yield
        await legacy.aclose()
        await pool.close()

    app = FastAPI(title="ratings", version="2.0.0", lifespan=lifespan)
    app.add_api_route("/rating/{video_id}", get_rating, methods=["GET"], response_model=None)
    app.add_api_route("/ratings/recalculate", post_recalculate, methods=["POST"])
    app.add_api_route("/health", health, methods=["GET"])
    app.add_api_route("/metrics", metrics, methods=["GET"], include_in_schema=False)
    return app


app = create_app()

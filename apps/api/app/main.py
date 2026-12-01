from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import secrets

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import (
    AsyncSessionLocal,
    engine,
    init_database_schema,
)
from app.routers import (
    auth,
    calendar,
    dashboard,
    doubts,
    health,
    review_queue,
    roadmap,
    science,
    study_cycle,
    summaries,
    system_desktop,
    tutor,
)
from app.seeds.seed_runner import seed_database
from app.services.rag_retriever import ensure_official_docs_seeded


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.bcl_desktop_mode or engine.dialect.name == "sqlite":
        await init_database_schema()
        async with AsyncSessionLocal() as session:
            await seed_database(session)
            await ensure_official_docs_seeded(session)
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Motor cognitivo local do Backend Cognitive Lab (Roadmap 2026, FSRS v5, "
            "Interleaving, Calibração Metacognitiva e RAG Híbrido Embarcado)."
        ),
        lifespan=lifespan,
    )

    @application.middleware("http")
    async def verify_desktop_ipc_token(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        expected_token = settings.desktop_ipc_token.strip()
        if (
            expected_token
            and request.method != "OPTIONS"
            and request.url.path not in ("/health", "/api/v1/health")
        ):
            provided = request.headers.get("X-BCL-Desktop-Token", "").strip()
            if not provided or not secrets.compare_digest(
                provided, expected_token
            ):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Invalid or missing desktop IPC token."},
                )
        return await call_next(request)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    all_routers = (
        health,
        auth,
        roadmap,
        study_cycle,
        review_queue,
        doubts,
        dashboard,
        calendar,
        science,
        summaries,
        tutor,
        system_desktop,
    )

    # Primary /api/v1 endpoints
    for router_module in all_routers:
        application.include_router(router_module.router, prefix="/api/v1")

    # Root-level convenience aliases
    application.include_router(health.router)
    for router_module in all_routers[1:]:
        application.include_router(
            router_module.router, include_in_schema=False
        )

    return application


app = create_app()

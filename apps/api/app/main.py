from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine
from app.routers import (
    auth,
    calendar,
    dashboard,
    health,
    review_queue,
    roadmap,
    science,
    study_cycle,
    tutor,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "API da Plataforma de Estudo Ativo para Backend baseada no "
            "Backend Developer Roadmap (2026) e em ciência cognitiva."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Primary /api/v1 endpoints
    for router_module in (
        health,
        auth,
        roadmap,
        study_cycle,
        review_queue,
        dashboard,
        calendar,
        science,
        tutor,
    ):
        application.include_router(router_module.router, prefix="/api/v1")

    # Root-level convenience aliases
    application.include_router(health.router)
    for router_module in (
        auth,
        roadmap,
        study_cycle,
        review_queue,
        dashboard,
        calendar,
        science,
        tutor,
    ):
        application.include_router(
            router_module.router, include_in_schema=False
        )

    return application


app = create_app()

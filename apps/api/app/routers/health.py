from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session, verify_database_connection
from app.schemas.health import HealthCheckResponse

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthCheckResponse,
    summary="Verify API, PostgreSQL, and pgvector readiness",
)
async def health_check(
    session: AsyncSession = Depends(get_db_session),
) -> HealthCheckResponse:
    try:
        db_ok, pgvector_enabled = await verify_database_connection(session)
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connection unavailable: {exc.__class__.__name__}",
        ) from exc

    if not db_ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database health query did not return expected response.",
        )

    return HealthCheckResponse(
        status="ok" if pgvector_enabled else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database="connected",
        pgvector_enabled=pgvector_enabled,
        timestamp=datetime.now(UTC),
    )

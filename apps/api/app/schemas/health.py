from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthCheckResponse(BaseModel):
    status: Literal["ok", "degraded"] = Field(
        description="Overall operational readiness of the API service."
    )
    service: str = Field(description="Application name.")
    version: str = Field(description="Semantic version of the backend API.")
    environment: str = Field(description="Runtime environment name.")
    database: Literal["connected", "disconnected"] = Field(
        description="Live PostgreSQL connection state."
    )
    pgvector_enabled: bool = Field(
        description="Whether the pgvector extension is active in PostgreSQL."
    )
    timestamp: datetime = Field(description="UTC timestamp of the health probe.")

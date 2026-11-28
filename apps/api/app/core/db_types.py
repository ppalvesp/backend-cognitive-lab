import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, TypeEngine

# Portable JSON column: uses binary JSONB on PostgreSQL and native JSON1 on SQLite.
PortableJSON = JSON().with_variant(JSONB(), "postgresql")


class UTCDateTime(TypeDecorator[datetime]):
    """
    Timezone-aware UTC DateTime across PostgreSQL and SQLite.

    SQLite stores datetimes as ISO-8601 strings and returns naive datetime
    instances by default; this decorator guarantees every read/write is
    normalized to timezone-aware UTC so Python comparisons never fail.
    """

    impl = DateTime
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(timezone=True)

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class PortableVector(TypeDecorator[list[float]]):
    """
    Portable embedding vector column.

    - On PostgreSQL: delegates to `pgvector.sqlalchemy.Vector(dim)`.
    - On SQLite (Embedded Desktop): serializes L2-normalized floats as compact JSON text
      for fast in-process cosine similarity without requiring C extensions or Docker.
    """

    impl = Text
    cache_ok = True

    def __init__(self, dim: int) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(
        self, value: list[float] | None, dialect: Dialect
    ) -> Any:
        if value is None:
            return None
        floats = [round(float(v), 6) for v in value]
        if dialect.name == "postgresql":
            return floats
        return json.dumps(floats, separators=(",", ":"))

    def process_result_value(
        self, value: Any, dialect: Dialect
    ) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [float(v) for v in value]
        if isinstance(value, str):
            parsed = json.loads(value)
            return [float(v) for v in parsed]
        return [float(v) for v in list(value)]

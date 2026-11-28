from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _build_async_engine(db_url: str) -> AsyncEngine:
    parsed = make_url(db_url)
    is_sqlite = parsed.get_backend_name() == "sqlite"

    if is_sqlite and parsed.database and parsed.database != ":memory:":
        Path(parsed.database).expanduser().resolve().parent.mkdir(
            parents=True, exist_ok=True
        )

    engine_kwargs: dict[str, Any] = {"echo": False}
    if is_sqlite:
        engine_kwargs["connect_args"] = {
            "check_same_thread": False,
            "timeout": 30,
        }
    else:
        engine_kwargs["pool_pre_ping"] = True

    created_engine = create_async_engine(db_url, **engine_kwargs)

    if is_sqlite:

        @event.listens_for(created_engine.sync_engine, "connect")
        def _configure_sqlite_pragmas(dbapi_connection: Any, _: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

    return created_engine


engine: AsyncEngine = _build_async_engine(settings.database_url)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def init_database_schema() -> None:
    """Idempotently create all tables on embedded SQLite (or unmigrated local DB)."""
    import app.models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a managed async SQLAlchemy database session."""
    async with AsyncSessionLocal() as session:
        yield session


async def verify_database_connection(session: AsyncSession) -> tuple[bool, bool]:
    """Execute a live query against SQLite or PostgreSQL and confirm vector search readiness."""
    ping_result = await session.execute(text("SELECT 1"))
    db_ok = ping_result.scalar_one() == 1

    dialect_name = session.get_bind().dialect.name
    if dialect_name == "sqlite":
        fk_result = await session.execute(text("PRAGMA foreign_keys"))
        _ = fk_result.scalar_one_or_none()
        # Embedded SQLite uses PortableVector + native in-process cosine similarity
        return db_ok, True

    vector_result = await session.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
    )
    pgvector_enabled = bool(vector_result.scalar_one())
    return db_ok, pgvector_enabled

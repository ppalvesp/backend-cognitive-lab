import asyncio
from collections.abc import AsyncGenerator
import os
import shutil
import tempfile

import pytest
from httpx import ASGITransport, AsyncClient

# Default pytest runs against an isolated embedded SQLite WAL database (zero Docker needed).
_PYTEST_DATA_DIR: str | None = None
if os.environ.get("BCL_TEST_POSTGRES", "").strip() != "1":
    _PYTEST_DATA_DIR = tempfile.mkdtemp(prefix="bcl_pytest_sqlite_")
    os.environ["BCL_DESKTOP_MODE"] = "1"
    os.environ["BCL_DATA_DIR"] = _PYTEST_DATA_DIR
    os.environ["PREFER_LOCAL_OLLAMA"] = "false"
    os.environ["OPENROUTER_API_KEY"] = ""
    os.environ.pop("BCL_DESKTOP_TOKEN", None)

from app.core.database import AsyncSessionLocal, engine, init_database_schema  # noqa: E402
from app.main import app  # noqa: E402
from app.seeds.seed_runner import seed_database  # noqa: E402

# Ensure schema exists before any test using ASGITransport(app=app) executes
asyncio.run(init_database_schema())


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _PYTEST_DATA_DIR and os.path.exists(_PYTEST_DATA_DIR):
        shutil.rmtree(_PYTEST_DATA_DIR, ignore_errors=True)


@pytest.fixture
async def seeded_db() -> None:
    await engine.dispose()
    await init_database_schema()
    async with AsyncSessionLocal() as session:
        await seed_database(session)
    await engine.dispose()


@pytest.fixture
async def api_client() -> AsyncGenerator[AsyncClient, None]:
    await engine.dispose()
    await init_database_schema()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await engine.dispose()

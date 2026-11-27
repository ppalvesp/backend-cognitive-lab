from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import AsyncSessionLocal, engine
from app.main import app
from app.seeds.seed_runner import seed_database


@pytest.fixture
async def seeded_db() -> None:
    await engine.dispose()
    async with AsyncSessionLocal() as session:
        await seed_database(session)
    await engine.dispose()


@pytest.fixture
async def api_client() -> AsyncGenerator[AsyncClient, None]:
    await engine.dispose()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await engine.dispose()

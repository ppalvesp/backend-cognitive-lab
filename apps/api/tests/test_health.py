from httpx import AsyncClient


async def test_root_health_endpoint_returns_200_and_pgvector_ready(
    api_client: AsyncClient,
) -> None:
    response = await api_client.get("/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["pgvector_enabled"] is True
    assert payload["service"] == "Backend Active Learning API"
    assert "timestamp" in payload


async def test_v1_health_alias_returns_200(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["pgvector_enabled"] is True

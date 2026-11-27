import uuid

from httpx import AsyncClient


async def test_register_duplicate_protection_login_and_me_flow(
    api_client: AsyncClient,
) -> None:
    unique_email = f"eng_{uuid.uuid4().hex[:10]}@backendlab.dev"
    password = "StrongPassword!2026"

    # 1. Register a new learner
    register_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email.upper(),
            "password": password,
            "name": "Ada Lovelace",
        },
    )
    assert register_resp.status_code == 201
    reg_data = register_resp.json()
    assert reg_data["token_type"] == "bearer"
    assert len(reg_data["access_token"]) > 30
    assert reg_data["user"]["email"] == unique_email
    assert reg_data["user"]["name"] == "Ada Lovelace"

    # 2. Duplicate registration must be rejected with 409 Conflict
    dup_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email,
            "password": password,
            "name": "Duplicate User",
        },
    )
    assert dup_resp.status_code == 409

    # 3. Wrong password must fail with 401 Unauthorized
    bad_login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "WrongPassword999"},
    )
    assert bad_login_resp.status_code == 401

    # 4. Valid JSON login returns fresh JWT
    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": password},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # 5. OAuth2 form-encoded login (/token) also succeeds
    oauth_resp = await api_client.post(
        "/api/v1/auth/token",
        data={"username": unique_email, "password": password},
    )
    assert oauth_resp.status_code == 200
    assert oauth_resp.json()["token_type"] == "bearer"

    # 6. Protected /me auto-resolves local user in single_user_mode, rejects malformed tokens
    local_me = await api_client.get("/api/v1/auth/me")
    assert local_me.status_code == 200
    assert local_me.json()["email"] == "local@backendlab.dev"

    invalid_me = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer malformed.token.value"},
    )
    assert invalid_me.status_code == 401

    # 7. Protected /me returns authenticated learner profile
    me_resp = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["email"] == unique_email
    assert me_data["id"] == reg_data["user"]["id"]


async def test_reset_profile_clears_progress_and_resets_level(
    api_client: AsyncClient,
) -> None:
    unique_email = f"reset_{uuid.uuid4().hex[:10]}@backendlab.dev"
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email,
            "password": "StrongPassword!2026",
            "name": "Reset Tester",
            "experience_level": "intermediate",
            "onboarding_completed": True,
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Log a study session so there is data to erase
    log_resp = await api_client.post(
        "/api/v1/calendar/sessions",
        headers=headers,
        json={
            "study_date": "2026-11-27",
            "duration_minutes": 25,
            "node_slug": "http-https",
        },
    )
    assert log_resp.status_code == 201

    reset_resp = await api_client.post("/api/v1/auth/me/reset", headers=headers)
    assert reset_resp.status_code == 200
    reset_data = reset_resp.json()
    assert reset_data["experience_level"] == "zero"
    assert reset_data["onboarding_completed"] is False

    cal_resp = await api_client.get("/api/v1/calendar", headers=headers)
    assert cal_resp.status_code == 200
    assert cal_resp.json()["summary"]["month_hours"] == 0

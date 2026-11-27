import uuid

from httpx import AsyncClient


async def test_retention_dashboard_aggregates_curve_calibration_and_history(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"dash_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "DashboardPassword!2026",
            "name": "Leslie Lamport",
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    cycle = (
        await api_client.get("/api/v1/study/internet-basics/units", headers=headers)
    ).json()
    pretest_id = cycle["units"][0]["id"]
    debug_id = cycle["units"][4]["id"]

    # 1 accurate medium-confidence attempt + 1 wrong high-confidence attempt
    await api_client.post(
        f"/api/v1/study/units/{pretest_id}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "answers": {"ib_q1": "b", "ib_q2": "a", "ib_q3": "c"}
            },
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    await api_client.post(
        f"/api/v1/study/units/{debug_id}/attempts",
        headers=headers,
        json={
            "user_answer": {"selected_option_id": "a"},
            "confidence_level": "high",
            "device_type": "mobile",
        },
    )

    dash_resp = await api_client.get(
        "/api/v1/dashboard/retention", headers=headers
    )
    assert dash_resp.status_code == 200
    dash = dash_resp.json()

    assert dash["active_cards_count"] == 2
    assert len(dash["phase_progress"]) == 6
    assert dash["phase_progress"][1]["started_nodes"] == 1
    assert [pt["day_offset"] for pt in dash["retention_curve"]] == [
        0,
        1,
        3,
        7,
        14,
        30,
    ]
    assert (
        dash["retention_curve"][0]["estimated_retention_pct"]
        > dash["retention_curve"][-1]["estimated_retention_pct"]
    )
    assert len(dash["cooling_cards"]) == 2
    assert dash["calibration"]["total_attempts"] == 2
    assert dash["calibration"]["illusion_of_competence_count"] == 1
    assert len(dash["recent_history"]) == 2

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_calendar_sessions_streaks_and_recommendations() -> None:
    transport = ASGITransport(app=app)
    unique_email = f"calendar-{uuid4().hex[:10]}@backendlab.dev"
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": unique_email,
                "password": "Password123!",
                "name": "Calendar Learner",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Set experience_level to zero -> daily 1.0h, weekly 5.0h, monthly 22.0h, yearly 260.0h
        onb = await client.patch(
            "/api/v1/auth/me/onboarding",
            headers=headers,
            json={"experience_level": "zero"},
        )
        assert onb.status_code == 200

        # Log 45 min yesterday + 60 min today -> 2-day streak
        res_y = await client.post(
            "/api/v1/calendar/sessions",
            headers=headers,
            json={
                "study_date": yesterday.isoformat(),
                "duration_minutes": 45,
                "node_slug": "web-real-life",
                "notes": "Fase 0.1 completa",
            },
        )
        assert res_y.status_code == 201

        res_t = await client.post(
            "/api/v1/calendar/sessions",
            headers=headers,
            json={
                "study_date": today.isoformat(),
                "duration_minutes": 60,
                "node_slug": "programming-logic-basics",
                "notes": "Lógica sem medo",
            },
        )
        assert res_t.status_code == 201
        today_session_id = res_t.json()["id"]

        cal_res = await client.get(
            f"/api/v1/calendar?year={today.year}&month={today.month}",
            headers=headers,
        )
        assert cal_res.status_code == 200
        cal = cal_res.json()

        assert cal["summary"]["today_minutes"] == 60
        assert cal["summary"]["today_hours"] == 1.0
        assert cal["summary"]["streak_days"] >= 2
        assert cal["recommendations"]["experience_level"] == "zero"
        assert cal["recommendations"]["daily"]["recommended_hours"] == 1.0
        assert cal["recommendations"]["weekly"]["recommended_hours"] == 5.0
        assert cal["recommendations"]["monthly"]["recommended_hours"] == 22.0
        assert cal["recommendations"]["yearly"]["recommended_hours"] == 260.0
        assert cal["recommendations"]["daily"]["progress_pct"] == 100.0

        today_entry = next(
            d for d in cal["days"] if d["date"] == today.isoformat()
        )
        assert today_entry["total_minutes"] == 60
        assert today_entry["intensity"] == 4
        assert "programming-logic-basics" in today_entry["topics"]

        # Switch profile to intermediate and verify recommended targets scale up
        onb_int = await client.patch(
            "/api/v1/auth/me/onboarding",
            headers=headers,
            json={"experience_level": "intermediate"},
        )
        assert onb_int.status_code == 200
        cal_int = (
            await client.get(
                f"/api/v1/calendar?year={today.year}&month={today.month}",
                headers=headers,
            )
        ).json()
        assert cal_int["recommendations"]["daily"]["recommended_hours"] == 2.0
        assert cal_int["recommendations"]["weekly"]["recommended_hours"] == 10.0
        assert cal_int["recommendations"]["monthly"]["recommended_hours"] == 43.0
        assert cal_int["recommendations"]["yearly"]["recommended_hours"] == 520.0

        # Delete today's session and verify removal
        del_res = await client.delete(
            f"/api/v1/calendar/sessions/{today_session_id}",
            headers=headers,
        )
        assert del_res.status_code == 204

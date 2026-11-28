import uuid

from httpx import AsyncClient
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.database import AsyncSessionLocal


@pytest.mark.asyncio
async def test_sqlite_wal_mode_runtime_config_and_portable_backup_roundtrip(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Verify SQLite WAL mode & foreign_keys PRAGMAs are active
    async with AsyncSessionLocal() as session:
        if session.get_bind().dialect.name == "sqlite":
            wal_mode = (
                await session.execute(text("PRAGMA journal_mode"))
            ).scalar_one()
            fk_enabled = (
                await session.execute(text("PRAGMA foreign_keys"))
            ).scalar_one()
            assert str(wal_mode).lower() == "wal"
            assert int(fk_enabled) == 1

    # 2. Verify runtime-config GET + PATCH persists to config.json and masks secret key
    cfg_before = await api_client.get("/api/v1/system/runtime-config")
    assert cfg_before.status_code == 200
    assert cfg_before.json()["desktop_mode"] is True

    cfg_patch = await api_client.patch(
        "/api/v1/system/runtime-config",
        json={
            "openrouter_api_key": "sk-or-v1-desktop-persisted-secret-9876",
            "openrouter_model": "google/gemini-2.5-pro",
            "minimize_to_tray": True,
        },
    )
    assert cfg_patch.status_code == 200
    patched = cfg_patch.json()
    assert patched["has_openrouter_api_key"] is True
    assert patched["openrouter_api_key_masked"] == "sk-or-...9876"
    assert patched["openrouter_model"] == "google/gemini-2.5-pro"
    assert patched["minimize_to_tray"] is True
    assert settings.openrouter_model == "google/gemini-2.5-pro"

    # Reset openrouter_api_key back to empty so subsequent offline tests stay deterministic
    await api_client.patch(
        "/api/v1/system/runtime-config",
        json={"openrouter_api_key": "", "openrouter_model": "google/gemini-2.5-flash"},
    )

    # 3. Create learner activity (FSRS card + attempt + calendar session), export .bclbackup, reset, and restore
    email = f"backup_{uuid.uuid4().hex[:8]}@backendlab.dev"
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "BackupPassword!2026",
            "name": "Backup Learner",
            "experience_level": "intermediate",
            "onboarding_completed": True,
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    cycle = (
        await api_client.get("/api/v1/study/internet-basics/units", headers=headers)
    ).json()
    pretest_id = cycle["units"][0]["id"]

    att = await api_client.post(
        f"/api/v1/study/units/{pretest_id}/attempts",
        headers=headers,
        json={
            "user_answer": {"answers": {"ib_q1": "b", "ib_q2": "a", "ib_q3": "c"}},
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert att.status_code == 201

    cal = await api_client.post(
        "/api/v1/calendar/sessions",
        headers=headers,
        json={
            "study_date": "2026-11-28",
            "duration_minutes": 40,
            "source": "timer",
            "node_slug": "internet-basics",
            "notes": "Sessão desktop nativa",
        },
    )
    assert cal.status_code == 201

    export_resp = await api_client.get(
        "/api/v1/system/backup/export", headers=headers
    )
    assert export_resp.status_code == 200
    backup_payload = export_resp.json()
    assert backup_payload["schema_version"] == 1
    assert len(backup_payload["checksum_sha256"]) == 64
    assert len(backup_payload["card_states"]) == 1
    assert len(backup_payload["attempt_logs"]) == 1
    assert len(backup_payload["study_time_logs"]) == 1

    # Tampered checksum must be rejected with 422
    tampered = dict(backup_payload)
    tampered["checksum_sha256"] = "0" * 64
    bad_import = await api_client.post(
        "/api/v1/system/backup/import", headers=headers, json=tampered
    )
    assert bad_import.status_code == 422

    # Wipe profile completely, then restore from backup
    await api_client.post("/api/v1/auth/me/reset", headers=headers)
    dash_wiped = (
        await api_client.get("/api/v1/dashboard/retention", headers=headers)
    ).json()
    assert dash_wiped["active_cards_count"] == 0

    restore_resp = await api_client.post(
        "/api/v1/system/backup/import", headers=headers, json=backup_payload
    )
    assert restore_resp.status_code == 200
    summary = restore_resp.json()
    assert summary["restored_card_states"] == 1
    assert summary["restored_attempts"] == 1
    assert summary["restored_study_sessions"] == 1
    assert summary["experience_level"] == "intermediate"

    dash_restored = (
        await api_client.get("/api/v1/dashboard/retention", headers=headers)
    ).json()
    assert dash_restored["active_cards_count"] == 1

    # 4. Verify X-BCL-Desktop-Token IPC protection rejects unauthorized callers
    monkeypatch.setattr(settings, "desktop_ipc_token", "secret-ipc-token-123")
    blocked = await api_client.get("/api/v1/roadmap")
    assert blocked.status_code == 403

    allowed = await api_client.get(
        "/api/v1/roadmap", headers={"X-BCL-Desktop-Token": "secret-ipc-token-123"}
    )
    assert allowed.status_code == 200
    # Health readiness probe stays reachable
    health_ok = await api_client.get("/health")
    assert health_ok.status_code == 200

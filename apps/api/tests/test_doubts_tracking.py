import uuid

from httpx import AsyncClient
import pytest

from app.core.config import settings


async def test_doubts_auto_capture_hierarchy_recurrence_and_lifecycle(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Use deterministic fallback so test does not depend on local Ollama daemon
    monkeypatch.setattr(settings, "prefer_local_ollama", False)
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"doubts_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "DoubtsPassword!2026",
            "name": "Doubt Tracker Learner",
            "experience_level": "zero",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Fetch Phase 0 node ("programming-logic-basics")
    units_resp = await api_client.get(
        "/api/v1/study/programming-logic-basics/units",
        headers=headers,
    )
    assert units_resp.status_code == 200
    node_data = units_resp.json()
    units_by_type = {u["unit_type"]: u for u in node_data["units"]}

    # 1. Submit faded_example with one wrong blank -> records exact Phase, Subphase, Exercise, Concept
    faded = units_by_type["faded_example"]
    blanks = faded["content_json"]["blanks"]
    wrong_blanks = {
        b["id"]: (
            "errado_proposital"
            if idx == 0
            else b["expected_answers"][0]
        )
        for idx, b in enumerate(blanks)
    }
    att1 = await api_client.post(
        f"/api/v1/study/units/{faded['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"blanks": wrong_blanks},
            "confidence_level": "medium",
            "device_type": "desktop",
        },
    )
    assert att1.status_code == 201

    # Repeat the exact same mistake -> increments occurrences to 2 instead of duplicating
    att2 = await api_client.post(
        f"/api/v1/study/units/{faded['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"blanks": wrong_blanks},
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert att2.status_code == 201

    # 2. Submit incomplete blind_summary -> captures uncovered rubric concepts
    summary_unit = units_by_type["blind_summary"]
    eval_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "unit_id": summary_unit["id"],
            "node_slug": "programming-logic-basics",
            "summary_text": "Variáveis guardam informações com nome dentro da memória.",
            "confidence_level": "medium",
            "device_type": "desktop",
        },
    )
    assert eval_resp.status_code == 200

    # 3. Submit wrong debug_challenge -> captures debug concept
    debug_unit = units_by_type["debug_challenge"]
    correct_opt = debug_unit["content_json"]["correct_option_id"]
    wrong_opt = next(
        opt["id"]
        for opt in debug_unit["content_json"]["options"]
        if opt["id"] != correct_opt
    )
    dbg_resp = await api_client.post(
        f"/api/v1/study/units/{debug_unit['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"selected_option_id": wrong_opt},
            "confidence_level": "low",
            "device_type": "desktop",
        },
    )
    assert dbg_resp.status_code == 201

    # 4. Query /api/v1/doubts and verify structured hierarchy + priority ranking
    doubts_resp = await api_client.get("/api/v1/doubts", headers=headers)
    assert doubts_resp.status_code == 200
    doubts = doubts_resp.json()

    assert doubts["total_open"] >= 4
    assert doubts["recurrent_count"] == 1
    assert doubts["weakest_subphase"]["node_slug"] == "programming-logic-basics"
    assert doubts["weakest_subphase"]["phase"] == 0

    top_item = doubts["top_weaknesses"][0]
    assert top_item["occurrences"] == 2
    assert top_item["phase"] == 0
    assert "Fase 0" in top_item["phase_title"]
    assert top_item["node_slug"] == "programming-logic-basics"
    assert "0.2" in top_item["node_title"]
    assert top_item["unit_type"] == "faded_example"
    assert "Etapa 3" in top_item["exercise_label"]

    # 5. Save personal note for real-life teacher and mark as resolved
    patch_resp = await api_client.patch(
        f"/api/v1/doubts/{top_item['id']}",
        headers=headers,
        json={
            "status": "resolved",
            "personal_note": "Perguntar ao professor sobre casos limite na sexta-feira.",
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["status"] == "resolved"
    assert "sexta-feira" in patched["personal_note"]

    # 6. Erring again on a resolved weakness automatically reopens it!
    att3 = await api_client.post(
        f"/api/v1/study/units/{faded['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"blanks": wrong_blanks},
            "confidence_level": "low",
            "device_type": "desktop",
        },
    )
    assert att3.status_code == 201

    after_reopen = (
        await api_client.get("/api/v1/doubts", headers=headers)
    ).json()
    reopened = next(
        it for it in after_reopen["items"] if it["id"] == top_item["id"]
    )
    assert reopened["status"] == "open"
    assert reopened["occurrences"] == 3
    # Personal note is preserved!
    assert "sexta-feira" in reopened["personal_note"]

    # 7. Manual doubt creation & deletion
    manual_resp = await api_client.post(
        "/api/v1/doubts",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "unit_type": "worked_example",
            "concept_label": "Diferença entre Banco de Dados e memória RAM",
            "detail": "Quero pesquisar exemplos reais de persistência em disco.",
            "personal_note": "Explorar com mentor.",
        },
    )
    assert manual_resp.status_code == 201
    manual_item = manual_resp.json()
    assert manual_item["source"] == "manual"
    assert manual_item["node_slug"] == "web-real-life"

    del_resp = await api_client.delete(
        f"/api/v1/doubts/{manual_item['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 204

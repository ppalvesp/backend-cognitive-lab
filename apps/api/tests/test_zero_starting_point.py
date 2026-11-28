import json
import uuid

import httpx
from httpx import AsyncClient
import pytest

from app.core.config import Settings, settings
from app.services.ai_grader import generate_conceptual_anchor


async def test_onboarding_experience_level_zero_unlocks_phase_zero(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    # 1. Register default beginner user -> Phase 0 is locked, recommended start is Phase 1
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"zero_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "ZeroStartPassword!2026",
            "name": "Iniciante Curioso",
        },
    )
    assert reg_resp.status_code == 201
    user_info = reg_resp.json()["user"]
    assert user_info["experience_level"] == "beginner"
    assert user_info["onboarding_completed"] is False
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    roadmap_before = (
        await api_client.get("/api/v1/roadmap", headers=headers)
    ).json()
    assert roadmap_before["phase_0_unlocked"] is False
    assert roadmap_before["recommended_phase"] == 1
    assert roadmap_before["recommended_start_slug"] == "internet-basics"
    p0_node_before = next(
        n for n in roadmap_before["nodes"] if n["slug"] == "web-real-life"
    )
    assert p0_node_before["mastery_status"] == "locked"

    # 2. Diagnostic onboarding chooses "zero" -> unlocks Phase 0 as recommended starting point
    patch_resp = await api_client.patch(
        "/api/v1/auth/me/onboarding",
        headers=headers,
        json={"experience_level": "zero"},
    )
    assert patch_resp.status_code == 200
    patch_data = patch_resp.json()
    assert patch_data["user"]["experience_level"] == "zero"
    assert patch_data["user"]["onboarding_completed"] is True
    assert patch_data["recommended_phase"] == 0
    assert patch_data["recommended_start_slug"] == "web-real-life"
    assert patch_data["phase_0_unlocked"] is True

    roadmap_after = (
        await api_client.get("/api/v1/roadmap", headers=headers)
    ).json()
    assert roadmap_after["phase_0_unlocked"] is True
    assert roadmap_after["recommended_phase"] == 0
    assert roadmap_after["recommended_start_slug"] == "web-real-life"
    p0_node_after = next(
        n for n in roadmap_after["nodes"] if n["slug"] == "web-real-life"
    )
    assert p0_node_after["mastery_status"] == "available"
    assert p0_node_after["is_recommended_start"] is True


async def test_phase_zero_three_nodes_have_full_five_stages_and_patient_tutor_tone(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "prefer_local_ollama", False)

    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"p0tutor_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "ZeroTutorPassword!2026",
            "name": "Aluno Do Zero",
            "experience_level": "zero",
            "onboarding_completed": True,
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    for slug in (
        "web-real-life",
        "programming-logic-basics",
        "developer-ecosystem",
    ):
        resp = await api_client.get(
            f"/api/v1/study/{slug}/units", headers=headers
        )
        assert resp.status_code == 200
        cycle = resp.json()
        assert cycle["phase"] == 0
        assert cycle["total_units"] == 5
        assert [u["unit_type"] for u in cycle["units"]] == [
            "pretest",
            "worked_example",
            "faded_example",
            "blind_summary",
            "debug_challenge",
        ]

    # Evaluate blind summary on Phase 0 node -> verifies patient_mentor tone
    eval_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "summary_text": (
                "O celular funciona como o cliente mostrando o cardápio, mas "
                "ainda não expliquei o resto."
            ),
            "confidence_level": "low",
            "device_type": "mobile",
        },
    )
    assert eval_resp.status_code == 200
    eval_data = eval_resp.json()
    assert eval_data["tutor_tone"] == "patient_mentor"
    assert any("Quase lá!" in gap for gap in eval_data["conceptual_gaps"])
    assert "ótima base" in eval_data["elaborative_follow_up"]


async def test_pretest_conceptual_anchor_endpoint_and_openrouter_guardrail(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    # 1. Test deterministic local fallback on both Phase 0 and Phase 1 pretest questions
    for slug, qid in (
        ("web-real-life", "p0_web_q1"),
        ("internet-basics", "ib_q1"),
    ):
        cycle = (await api_client.get(f"/api/v1/study/{slug}/units")).json()
        pretest_unit_id = cycle["units"][0]["id"]

        anchor_resp = await api_client.post(
            "/api/v1/study/pretest-anchor",
            json={"unit_id": pretest_unit_id, "question_id": qid},
        )
        assert anchor_resp.status_code == 200
        anchor_data = anchor_resp.json()
        assert anchor_data["source_mode"] == "deterministic_anchor_fallback"
        assert len(anchor_data["analogy"]) > 30
        assert len(anchor_data["guiding_question"]) > 15
        # Must never leak explicit answer letter
        assert "alternativa b" not in anchor_data["analogy"].lower()

    # 2. Test OpenRouter Structured Outputs path for Conceptual Anchor
    def mock_anchor_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert (
            body["response_format"]["json_schema"]["name"]
            == "pretest_conceptual_anchor"
        )
        return httpx.Response(
            200,
            json={
                "model": "google/gemini-2.5-flash",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "analogy": "Pense em um cofre de hotel versus uma prateleira aberta no saguão.",
                                    "guiding_question": "Onde faz mais sentido validar a chave mestra?",
                                }
                            )
                        }
                    }
                ],
            },
        )

    cfg = Settings(
        openrouter_api_key="sk-or-anchor-test",
        openrouter_model="google/gemini-2.5-flash",
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(mock_anchor_handler)
    ) as client:
        llm_anchor = await generate_conceptual_anchor(
            question_id="p0_web_q2",
            node_title="0.1 Como a Web Funciona na Vida Real",
            question_data={"prompt": "Por que validar no servidor?", "options": []},
            active_settings=cfg,
            http_client=client,
        )
    assert llm_anchor.source_mode == "openrouter_llm"
    assert "cofre de hotel" in llm_anchor.analogy

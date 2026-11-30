from datetime import UTC, datetime, timedelta
import json
import uuid

import httpx
from httpx import AsyncClient
import pytest
from sqlalchemy import update

from app.core.config import Settings, settings
from app.core.database import AsyncSessionLocal
from app.models.progress import UserCardState
from app.services.ai_grader import grade_blind_summary


async def test_interleaved_review_queue_and_grading_lifecycle(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"fsrs_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "ReviewPassword!2026",
            "name": "Barbara Liskov",
        },
    )
    assert reg_resp.status_code == 201
    user_id = uuid.UUID(reg_resp.json()["user"]["id"])
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    # Collect 2 reviewable units from each of the 3 Phase 1 nodes (6 cards total)
    created_units: list[tuple[str, str]] = []
    for slug in ("internet-basics", "http-https", "dns-and-hosting"):
        cycle = (
            await api_client.get(f"/api/v1/study/{slug}/units", headers=headers)
        ).json()
        pretest_id = cycle["units"][0]["id"]
        debug_id = cycle["units"][4]["id"]
        created_units.append((slug, pretest_id))
        created_units.append((slug, debug_id))

        # Trigger high-confidence wrong attempt on dns-and-hosting debug unit
        conf = "high" if slug == "dns-and-hosting" else "low"
        r1 = await api_client.post(
            f"/api/v1/study/units/{pretest_id}/attempts",
            headers=headers,
            json={
                "user_answer": {"answers": {}},
                "confidence_level": "low",
                "device_type": "mobile",
            },
        )
        assert r1.status_code == 201

        r2 = await api_client.post(
            f"/api/v1/study/units/{debug_id}/attempts",
            headers=headers,
            json={
                "user_answer": {"selected_option_id": "wrong"},
                "confidence_level": conf,
                "device_type": "mobile",
            },
        )
        assert r2.status_code == 201

    # Age all 6 cards so due_date <= now in PostgreSQL
    past_due = datetime.now(UTC) - timedelta(hours=2)
    async with AsyncSessionLocal() as session:
        await session.execute(
            update(UserCardState)
            .where(UserCardState.user_id == user_id)
            .values(due_date=past_due)
        )
        await session.commit()

    # Fetch interleaved daily review queue
    queue_resp = await api_client.get("/api/v1/review/queue", headers=headers)
    assert queue_resp.status_code == 200
    queue = queue_resp.json()

    assert queue["total_due"] == 6
    assert queue["returned_count"] == 6
    assert queue["distinct_nodes_count"] == 3
    assert queue["is_interleaved"] is True
    assert queue["illusion_alerts_count"] == 1
    assert queue["science_tip"]["principle_tag"] == "interleaving"

    # First item must be the illusion_of_competence card, and no adjacent items share node_slug
    items = queue["items"]
    assert items[0]["priority_reason"] == "illusion_of_competence"
    assert items[0]["node_slug"] == "dns-and-hosting"
    for idx in range(len(items) - 1):
        assert items[idx]["node_slug"] != items[idx + 1]["node_slug"]

    # Grade a card with Easy (rating=4) -> pushed days into the future and leaves due queue
    target_unit_id = items[0]["unit_id"]
    grade_easy = await api_client.post(
        "/api/v1/review/grade",
        headers=headers,
        json={
            "unit_id": target_unit_id,
            "rating": 4,
            "confidence_level": "high",
            "device_type": "mobile",
        },
    )
    assert grade_easy.status_code == 200
    easy_data = grade_easy.json()
    assert easy_data["state"] == "review"
    assert easy_data["interval_days"] >= 4.0
    assert easy_data["calibration"]["illusion_of_competence"] is False

    # Grade another card with Again (rating=1) + high confidence -> triggers illusion_of_competence
    second_unit_id = items[1]["unit_id"]
    grade_miss = await api_client.post(
        "/api/v1/review/grade",
        headers=headers,
        json={
            "unit_id": second_unit_id,
            "rating": 1,
            "confidence_level": "high",
            "device_type": "mobile",
        },
    )
    assert grade_miss.status_code == 200
    miss_data = grade_miss.json()
    assert miss_data["state"] == "relearning"
    assert miss_data["calibration"]["status"] == "illusion_of_competence"
    assert miss_data["calibration"]["illusion_of_competence"] is True
    assert (
        miss_data["calibration"]["science_tip"]["principle_tag"]
        == "metacognitive_calibration"
    )

    # Queue now has 4 remaining overdue cards (the 2 graded cards have future due_dates)
    queue_after = (
        await api_client.get("/api/v1/review/queue", headers=headers)
    ).json()
    assert queue_after["total_due"] == 4


async def test_evaluate_summary_endpoint_deterministic_fallback_and_calibration(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "prefer_local_ollama", False)
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"summary_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "SummaryPassword!2026",
            "name": "Edsger Dijkstra",
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    # 1. Incomplete blind summary with high confidence -> fails rubric & flags illusion_of_competence
    partial_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "internet-basics",
            "summary_text": (
                "Quando a porta está fechada o servidor responde imediatamente "
                "com um pacote RST para o SYN do handshake, gerando Connection Refused."
            ),
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert partial_resp.status_code == 200
    partial = partial_resp.json()
    assert partial["grader_mode"] == "deterministic_rubric_fallback"
    assert partial["passed"] is False
    assert len(partial["conceptual_gaps"]) == 2
    assert partial["illusion_of_competence"] is True
    assert partial["science_ref"]["principle_tag"] == "self_explanation"

    # 2. Complete causal blind summary covering all 3 required concepts -> passes rubric
    complete_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "internet-basics",
            "summary_text": (
                "Uma porta fechada responde imediatamente com um pacote RST ao SYN "
                "do handshake TCP porque o host está ativo e rejeita a conexão na hora. "
                "Já quando um firewall descarta (DROP) o pacote silenciosamente, o cliente "
                "não recebe resposta e precisa retransmitir até estourar o timeout. "
                "No container, fazer bind em 127.0.0.1 escuta só na interface de loopback "
                "interna, enquanto 0.0.0.0 aceita conexões externas pela interface bridge."
            ),
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert complete_resp.status_code == 200
    complete = complete_resp.json()
    assert complete["grader_mode"] == "deterministic_rubric_fallback"
    assert complete["passed"] is True
    assert complete["score"] >= 0.95
    assert complete["conceptual_gaps"] == []
    assert complete["illusion_of_competence"] is False


async def test_openrouter_structured_outputs_integration_and_error_fallback() -> None:
    captured_requests: list[httpx.Request] = []

    def mock_openrouter_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "google/gemini-2.5-flash"
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["strict"] is True

        llm_json = {
            "score": 0.86,
            "concept_breakdown": [
                {
                    "concept_id": "post_non_idempotent_retry",
                    "label": "Risco de duplicação em retry de POST",
                    "covered": True,
                    "evidence_or_gap": "Explicou perda do ACK e duplicação de cobrança.",
                },
                {
                    "concept_id": "idempotency_key_status",
                    "label": "Chave de idempotência",
                    "covered": True,
                    "evidence_or_gap": "Citou Idempotency-Key e 409 Conflict.",
                },
                {
                    "concept_id": "https_url_logging_leak",
                    "label": "Vazamento de URL em logs",
                    "covered": False,
                    "evidence_or_gap": "Faltou mencionar logs de proxy reverso.",
                },
            ],
            "conceptual_gaps": [
                "Explicar que URLs cifradas no TLS ainda ficam gravadas em logs de proxies e servidores."
            ],
            "detected_misconceptions": [],
            "elaborative_follow_up": (
                "Por que um token enviado na query string continua vulnerável "
                "mesmo com TLS 1.3 ativo?"
            ),
        }
        return httpx.Response(
            200,
            json={
                "model": "google/gemini-2.5-flash",
                "choices": [{"message": {"content": json.dumps(llm_json)}}],
            },
        )

    custom_settings = Settings(
        openrouter_api_key="sk-or-v1-test-structured-key",
        openrouter_model="google/gemini-2.5-flash",
        openrouter_base_url="https://openrouter.ai/api/v1",
    )
    rubric = {
        "minimum_passing_score": 0.70,
        "required_concepts": [
            {
                "concept_id": "post_non_idempotent_retry",
                "label": "Risco de duplicação",
                "keywords": ["post", "duplic"],
                "weight": 1.0,
                "description": "Explicar duplicação em POST.",
            }
        ],
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(mock_openrouter_handler)
    ) as mock_client:
        result = await grade_blind_summary(
            summary_text="POST pode duplicar pagamentos em retries; usamos Idempotency-Key.",
            node_title="Protocolo HTTP/HTTPS",
            content_json={"elaborative_prompt": "Por que POST duplica?"},
            rubric_json=rubric,
            active_settings=custom_settings,
            http_client=mock_client,
        )

    assert len(captured_requests) == 1
    assert (
        str(captured_requests[0].url)
        == "https://openrouter.ai/api/v1/chat/completions"
    )
    assert (
        captured_requests[0].headers["Authorization"]
        == "Bearer sk-or-v1-test-structured-key"
    )
    assert result.grader_mode == "openrouter_llm"
    assert result.passed is True
    assert result.score == 0.86
    assert len(result.conceptual_gaps) == 1

    # Simulate upstream 503 -> must cleanly degrade to deterministic rubric fallback
    def failing_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "Upstream overloaded"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(failing_handler)
    ) as failing_client:
        fallback_result = await grade_blind_summary(
            summary_text=(
                "Repetir um POST quando a resposta cai gera duplicação porque o "
                "método não é idempotente por natureza no servidor."
            ),
            node_title="Protocolo HTTP/HTTPS",
            content_json={"min_words": 15},
            rubric_json=rubric,
            active_settings=custom_settings,
            http_client=failing_client,
        )

    assert fallback_result.grader_mode == "deterministic_rubric_fallback"
    assert fallback_result.passed is True


async def test_gibberish_and_hallucinated_llm_scores_are_strictly_rejected(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import ai_grader
    from app.services.ai_grader import (
        ConceptBreakdownItem,
        _LLMStructuredPayload,
        _reconcile_llm_score,
    )

    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"gibberish_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "GibberishPassword!2026",
            "name": "Gibberish Guard Tester",
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    # 1. When prefer_local_ollama=True in Desktop mode and Ollama is unreachable,
    #    the API MUST return 503 instead of silently running a keyword script.
    monkeypatch.setattr(settings, "prefer_local_ollama", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "ollama_base_url", "http://127.0.0.1:1")
    offline_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "summary_text": "asokldjsalkdslakjsalkdjdsakld",
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert offline_resp.status_code == 503
    assert "Ollama" in offline_resp.json()["detail"]

    # 2. When local Ollama evaluates "asokldjsalkdslakjsalkdjdsakld" and marks concepts uncovered,
    #    even if it tried to hallucinate score=0.95, reconciled score is strictly 0.0.
    hallucinated_payload = _LLMStructuredPayload(
        score=0.95,
        concept_breakdown=[
            ConceptBreakdownItem(
                concept_id="c1",
                label="Cliente",
                covered=False,
                evidence_or_gap="Texto aleatório sem explicação.",
            ),
            ConceptBreakdownItem(
                concept_id="c2",
                label="Servidor",
                covered=False,
                evidence_or_gap="Texto aleatório sem explicação.",
            ),
        ],
        conceptual_gaps=["Faltou explicar cliente e servidor."],
        detected_misconceptions=["Texto sem sentido."],
        elaborative_follow_up="Como cliente e servidor se comunicam?",
    )
    reconciled = _reconcile_llm_score(
        hallucinated_payload,
        {
            "required_concepts": [
                {"concept_id": "c1", "weight": 1.0},
                {"concept_id": "c2", "weight": 1.0},
            ]
        },
    )
    assert reconciled == 0.0

    # 2b. When all concepts are covered and there are no gaps/misconceptions,
    #     an arbitrary lower LLM score (e.g. 0.75) reconciles to 1.0; if gaps exist, 0.75 is kept.
    full_covered_no_gaps = _LLMStructuredPayload(
        score=0.75,
        concept_breakdown=[
            ConceptBreakdownItem(
                concept_id="c1",
                label="Cliente",
                covered=True,
                evidence_or_gap="Explicou cliente.",
            ),
            ConceptBreakdownItem(
                concept_id="c2",
                label="Servidor",
                covered=True,
                evidence_or_gap="Explicou servidor.",
            ),
        ],
        conceptual_gaps=[],
        detected_misconceptions=[],
        elaborative_follow_up="Como escalar isso?",
    )
    rubric_two = {
        "required_concepts": [
            {"concept_id": "c1", "weight": 1.0},
            {"concept_id": "c2", "weight": 1.0},
        ]
    }
    assert _reconcile_llm_score(full_covered_no_gaps, rubric_two) == 1.0

    full_covered_with_gap = full_covered_no_gaps.model_copy(
        update={"conceptual_gaps": ["Faltou detalhar o código de status."]}
    )
    assert _reconcile_llm_score(full_covered_with_gap, rubric_two) == 0.75

    # Verify the Ollama grading path is invoked directly without keyword-script shortcuts
    async def fake_ollama_grader(**kwargs):  # type: ignore[no-untyped-def]
        return ai_grader.BlindSummaryEvaluationResult(
            score=0.0,
            passed=False,
            grader_mode="ollama_local_rag",
            model_used="qwen3:8b",
            tutor_tone="standard_technical",
            concept_breakdown=hallucinated_payload.concept_breakdown,
            conceptual_gaps=hallucinated_payload.conceptual_gaps,
            detected_misconceptions=hallucinated_payload.detected_misconceptions,
            elaborative_follow_up=hallucinated_payload.elaborative_follow_up,
            mcp_tools_used=list(kwargs.get("mcp_tools_used") or []),
            rag_citations=[],
        )

    monkeypatch.setattr(ai_grader, "_grade_via_ollama_rag", fake_ollama_grader)
    ollama_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "summary_text": "asokldjsalkdslakjsalkdjdsakld",
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert ollama_resp.status_code == 200
    o_data = ollama_resp.json()
    assert o_data["grader_mode"] == "ollama_local_rag"
    assert o_data["score"] == 0.0
    assert o_data["passed"] is False
    assert o_data["illusion_of_competence"] is True


async def test_discursive_review_evaluate_answer_uses_rag_mcp_and_auto_schedules_fsrs(
    api_client: AsyncClient,
    seeded_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "prefer_local_ollama", False)

    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"discrev_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "DiscursivePassword!2026",
            "name": "Discursive Review Tester",
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    cycle = (
        await api_client.get("/api/v1/study/internet-basics/units", headers=headers)
    ).json()
    blind_unit_id = next(
        u["id"] for u in cycle["units"] if u["unit_type"] == "blind_summary"
    )

    # 1. Gibberish in discursive review -> rejected with score 0.0 and FSRS rating=1 (Again)
    bad_resp = await api_client.post(
        "/api/v1/review/evaluate-answer",
        headers=headers,
        json={
            "unit_id": blind_unit_id,
            "user_answer_text": "asokldjsalkdslakjsalkdjdsakld",
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert bad_resp.status_code == 200
    bad = bad_resp.json()
    assert bad["score"] == 0.0
    assert bad["passed"] is False
    assert bad["grade"]["rating"] == 1
    assert bad["grade"]["calibration"]["illusion_of_competence"] is True
    assert len(bad["mcp_tools_used"]) == 3

    # 2. Accurate discursive answer -> approved with RAG citations + MCP tools + FSRS rating >= 3
    good_resp = await api_client.post(
        "/api/v1/review/evaluate-answer",
        headers=headers,
        json={
            "unit_id": blind_unit_id,
            "user_answer_text": (
                "Uma porta fechada responde imediatamente com pacote RST ao SYN do handshake TCP, "
                "enquanto um firewall com regra DROP descarta silenciosamente causando retransmissões até timeout. "
                "No container, 127.0.0.1 escuta apenas loopback interno, já 0.0.0.0 aceita conexões externas."
            ),
            "confidence_level": "high",
            "device_type": "desktop",
        },
    )
    assert good_resp.status_code == 200
    good = good_resp.json()
    assert good["passed"] is True
    assert good["score"] >= 0.9
    assert good["grade"]["rating"] >= 3
    assert len(good["mcp_tools_used"]) == 3
    assert len(good["rag_citations"]) >= 1

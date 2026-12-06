import json
import uuid

from httpx import AsyncClient

from app.core.config import get_seeds_dir
from app.core.database import AsyncSessionLocal
from app.mcp_server import tool_get_allowed_vocabulary, tool_search_official_docs
from app.services.curriculum_validator import (
    get_allowed_node_slugs,
    validate_roadmap_curriculum,
)


def test_all_twenty_nine_subphases_pass_curriculum_scaffolding_linter() -> None:
    seed_path = get_seeds_dir() / "roadmap_seed.json"
    payload = json.loads(seed_path.read_text(encoding="utf-8"))

    assert len(payload["nodes"]) == 29
    assert len(payload["learning_units"]) == 29

    violations = validate_roadmap_curriculum(payload)
    assert violations == [], "Curriculum violations found:\n" + "\n".join(violations)

    for slug, units in payload["learning_units"].items():
        pretest_questions = units[0]["content_json"]["questions"]
        for q in pretest_questions:
            assert len(q.get("anchor_analogy", "")) >= 30, f"Missing anchor_analogy in {slug}/{q['id']}"
            assert len(q.get("anchor_guiding_question", "")) >= 15, f"Missing anchor_guiding_question in {slug}/{q['id']}"
        foundations = units[1]["content_json"].get("foundations") or []
        assert len(foundations) >= 4, f"Expected >= 4 foundations in {slug}, got {len(foundations)}"

    docs_path = get_seeds_dir() / "official_docs_seed.json"
    docs_payload = json.loads(docs_path.read_text(encoding="utf-8"))
    covered_doc_slugs = {d.get("introduced_in_slug") for d in docs_payload}
    all_node_slugs = {n["slug"] for n in payload["nodes"]}
    assert all_node_slugs.issubset(covered_doc_slugs), (
        f"Missing RAG official docs for subphases: {sorted(all_node_slugs - covered_doc_slugs)}"
    )


async def test_mcp_vocabulary_and_rag_respect_subphase_prerequisites(
    seeded_db: None,
) -> None:
    seed_path = get_seeds_dir() / "roadmap_seed.json"
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    nodes_by_slug = {n["slug"]: n for n in payload["nodes"]}

    # 0.1 web-real-life must NOT include 0.2 or 0.3 or Phase 1+
    p01_allowed = get_allowed_node_slugs(nodes_by_slug, "web-real-life")
    assert p01_allowed == {"web-real-life"}

    # 1.1 internet-basics includes Phase 0 foundations + internet-basics only
    p11_allowed = get_allowed_node_slugs(nodes_by_slug, "internet-basics")
    assert "python-backend-core" not in p11_allowed
    assert "rest-apis-and-openapi" not in p11_allowed
    assert "docker-and-containers" not in p11_allowed

    async with AsyncSessionLocal() as session:
        vocab_01 = await tool_get_allowed_vocabulary(
            session, max_phase=0, node_slug="web-real-life"
        )
        terms_01_str = " ".join(vocab_01["taught_terms"])
        assert "pedido_do_cliente" in terms_01_str
        assert "def" not in terms_01_str
        assert "FastAPI" not in terms_01_str

        docs_01 = await tool_search_official_docs(
            session,
            query="FastAPI Pydantic 422 type hints",
            max_phase=0,
            allowed_node_slugs=vocab_01["allowed_node_slugs"],
            top_k=5,
        )
        returned_slugs = {d["slug"] for d in docs_01}
        assert "fastapi-routing-decorators-json" not in returned_slugs
        assert "py312-type-hints-annotations" not in returned_slugs


async def test_review_queue_blocks_unstudied_future_modules_and_evaluates_polymorphic_cards(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"polyrev_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "PolyReviewPassword!2026",
            "name": "Iniciante Fase Zero",
            "experience_level": "zero",
            "onboarding_completed": True,
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    # 1. Brand-new learner with zero studied units -> queue MUST be empty even with include_new=true!
    empty_q = (
        await api_client.get(
            "/api/v1/review/queue?include_new=true", headers=headers
        )
    ).json()
    assert empty_q["total_studied_cards"] == 0
    assert empty_q["returned_count"] == 0
    assert empty_q["items"] == []

    # 2. Learner studies ONLY 0.1 web-real-life (pretest, worked, faded, debug)
    cycle = (
        await api_client.get("/api/v1/study/web-real-life/units", headers=headers)
    ).json()
    units_by_type = {u["unit_type"]: u for u in cycle["units"]}

    # Complete pretest, worked_example, faded_example, and debug_challenge
    await api_client.post(
        f"/api/v1/study/units/{units_by_type['pretest']['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "answers": {
                    "p0_web_q1": "b",
                    "p0_web_q2": "b",
                    "p0_web_q3": "b",
                }
            },
            "confidence_level": "medium",
        },
    )
    await api_client.post(
        f"/api/v1/study/units/{units_by_type['worked_example']['id']}/attempts",
        headers=headers,
        json={"user_answer": {"studied": True}, "confidence_level": "medium"},
    )
    await api_client.post(
        f"/api/v1/study/units/{units_by_type['faded_example']['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "blanks": {
                    "blank_1": "saldo_no_banco",
                    "blank_2": "novo_saldo",
                    "blank_3": "=",
                }
            },
            "confidence_level": "medium",
        },
    )
    await api_client.post(
        f"/api/v1/study/units/{units_by_type['debug_challenge']['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"selected_option_id": "b"},
            "confidence_level": "medium",
        },
    )

    # 3. Practice-ahead returns ONLY the 3 reviewable studied cards from web-real-life
    #    (never worked_example, and NEVER Phase 1 HTTP/DNS!)
    ahead_q = (
        await api_client.get(
            "/api/v1/review/queue?include_new=true", headers=headers
        )
    ).json()
    assert ahead_q["total_studied_cards"] == 3
    assert ahead_q["returned_count"] == 3
    assert {item["node_slug"] for item in ahead_q["items"]} == {"web-real-life"}
    assert "worked_example" not in {item["unit_type"] for item in ahead_q["items"]}

    # 4. Evaluate objective MCQ (pretest), inline blanks (faded_example), and debug_challenge
    mcq_eval = await api_client.post(
        "/api/v1/review/evaluate-objective",
        headers=headers,
        json={
            "unit_id": units_by_type["pretest"]["id"],
            "question_id": "p0_web_q2",
            "selected_option_id": "b",
            "confidence_level": "high",
        },
    )
    assert mcq_eval.status_code == 200
    assert mcq_eval.json()["is_correct"] is True
    assert mcq_eval.json()["grade"]["rating"] == 4

    faded_eval = await api_client.post(
        "/api/v1/review/evaluate-objective",
        headers=headers,
        json={
            "unit_id": units_by_type["faded_example"]["id"],
            "blanks": {
                "blank_1": "saldo_no_banco",
                "blank_2": "novo_saldo",
                "blank_3": "=",
            },
            "confidence_level": "medium",
        },
    )
    assert faded_eval.status_code == 200
    assert faded_eval.json()["is_correct"] is True
    assert faded_eval.json()["score"] == 1.0
    assert faded_eval.json()["grade"]["rating"] == 3

    debug_miss = await api_client.post(
        "/api/v1/review/evaluate-objective",
        headers=headers,
        json={
            "unit_id": units_by_type["debug_challenge"]["id"],
            "selected_option_id": "a",
            "confidence_level": "high",
        },
    )
    assert debug_miss.status_code == 200
    assert debug_miss.json()["is_correct"] is False
    assert debug_miss.json()["grade"]["rating"] == 1
    assert (
        debug_miss.json()["grade"]["calibration"]["illusion_of_competence"]
        is True
    )

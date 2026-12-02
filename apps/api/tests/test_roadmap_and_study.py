import uuid

from httpx import AsyncClient

EXPECTED_STAGE_ORDER = [
    "pretest",
    "worked_example",
    "faded_example",
    "blind_summary",
    "debug_challenge",
]


async def test_roadmap_graph_lists_all_five_phases_and_valid_dag(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    resp = await api_client.get("/api/v1/roadmap")
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_nodes"] == 29
    assert data["total_seeded_units"] == 145
    assert [p["phase"] for p in data["phases"]] == [0, 1, 2, 3, 4, 5]
    assert data["phases"][0]["seeded_nodes"] == 3
    assert data["phases"][1]["seeded_nodes"] == 6
    assert all(p["seeded_nodes"] == p["total_nodes"] for p in data["phases"])

    slugs = {node["slug"] for node in data["nodes"]}
    assert {
        "internet-basics",
        "http-https",
        "dns-and-hosting",
        "postgresql-fundamentals",
        "automated-testing",
        "resilience-patterns",
        "embeddings-pgvector-rag",
    }.issubset(slugs)

    assert len(data["edges"]) > 20
    for edge in data["edges"]:
        assert edge["source"] in slugs
        assert edge["target"] in slugs
        assert edge["source"] != edge["target"]


async def test_roadmap_node_detail_and_not_found(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    ok_resp = await api_client.get("/api/v1/roadmap/http-https")
    assert ok_resp.status_code == 200
    detail = ok_resp.json()
    assert detail["slug"] == "http-https"
    assert detail["phase"] == 1
    assert detail["available_units_count"] == 5
    assert [u["unit_type"] for u in detail["units"]] == EXPECTED_STAGE_ORDER

    missing_resp = await api_client.get("/api/v1/roadmap/non-existent-node")
    assert missing_resp.status_code == 404


async def test_phase_one_core_nodes_have_complete_five_stage_units_and_science_tips(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    for slug in ("internet-basics", "http-https", "dns-and-hosting"):
        resp = await api_client.get(f"/api/v1/study/{slug}/units")
        assert resp.status_code == 200
        cycle = resp.json()
        assert cycle["slug"] == slug
        assert cycle["total_units"] == 5
        assert cycle["pretest_completed"] is False

        units = cycle["units"]
        assert [u["order_index"] for u in units] == [1, 2, 3, 4, 5]
        assert [u["unit_type"] for u in units] == EXPECTED_STAGE_ORDER

        for unit in units:
            assert unit["content_json"].get("title")
            assert unit["science_ref"] is not None
            assert unit["science_ref"]["ui_tip"]


async def test_science_references_endpoint_returns_all_seven_empirical_papers(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    resp = await api_client.get("/api/v1/science")
    assert resp.status_code == 200
    refs = resp.json()
    assert len(refs) == 7

    tags = {item["principle_tag"] for item in refs}
    assert tags == {
        "pretesting_effect",
        "cognitive_load_faded_examples",
        "self_explanation",
        "retrieval_practice",
        "spaced_repetition",
        "interleaving",
        "metacognitive_calibration",
    }

    single_resp = await api_client.get("/api/v1/science/interleaving")
    assert single_resp.status_code == 200
    assert single_resp.json()["year"] == 2007


async def test_authenticated_attempt_unlocks_pretest_and_flags_calibration_alert(
    api_client: AsyncClient,
    seeded_db: None,
) -> None:
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"study_{uuid.uuid4().hex[:10]}@backendlab.dev",
            "password": "StudyPassword!2026",
            "name": "Grace Hopper",
        },
    )
    assert reg_resp.status_code == 201
    headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    cycle_before = (
        await api_client.get("/api/v1/study/internet-basics/units", headers=headers)
    ).json()
    assert cycle_before["pretest_completed"] is False

    pretest_unit = cycle_before["units"][0]
    debug_unit = cycle_before["units"][4]

    # Submit accurate pretest answers
    attempt_resp = await api_client.post(
        f"/api/v1/study/units/{pretest_unit['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "answers": {"ib_q1": "b", "ib_q2": "a", "ib_q3": "c"}
            },
            "confidence_level": "medium",
            "device_type": "desktop",
        },
    )
    assert attempt_resp.status_code == 201
    attempt_data = attempt_resp.json()
    assert attempt_data["is_correct"] is True
    assert attempt_data["score"] == 1.0
    assert attempt_data["calibration_alert"] is None

    # Pretest gate is now marked completed for this user
    cycle_after = (
        await api_client.get("/api/v1/study/internet-basics/units", headers=headers)
    ).json()
    assert cycle_after["pretest_completed"] is True

    # Submit high-confidence wrong answer -> triggers illusion_of_competence alert
    overconfident_resp = await api_client.post(
        f"/api/v1/study/units/{debug_unit['id']}/attempts",
        headers=headers,
        json={
            "user_answer": {"selected_option_id": "a"},
            "confidence_level": "high",
            "device_type": "mobile",
        },
    )
    assert overconfident_resp.status_code == 201
    overconfident_data = overconfident_resp.json()
    assert overconfident_data["is_correct"] is False
    assert overconfident_data["calibration_alert"] == "illusion_of_competence"

    # Roadmap reflects in_progress state for authenticated learner
    roadmap_resp = await api_client.get("/api/v1/roadmap", headers=headers)
    assert roadmap_resp.status_code == 200
    ib_node = next(
        n for n in roadmap_resp.json()["nodes"] if n["slug"] == "internet-basics"
    )
    assert ib_node["mastery_status"] == "in_progress"

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import app
from app.services import rag_tutor


@pytest.mark.asyncio
async def test_tutor_status_rag_citations_and_multi_turn_chat(
    monkeypatch: pytest.MonkeyPatch,
    seeded_db: None,
) -> None:
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Verify runtime status & pgvector official docs seed
        st_resp = await client.get("/api/v1/tutor/status")
        assert st_resp.status_code == 200
        st = st_resp.json()
        assert st["indexed_doc_chunks"] >= 12
        assert st["configured_chat_model"] == "qwen3:8b"
        assert st["configured_embed_model"] == "bge-m3"
        assert "search_official_docs" in st["mcp_tools"]
        assert "get_active_study_context" in st["mcp_tools"]
        assert "get_allowed_vocabulary" in st["mcp_tools"]

        # 2. Verify deterministic offline RAG fallback when both Ollama and OpenRouter are disabled
        offline_cfg = Settings(
            bcl_desktop_mode=False,
            prefer_local_ollama=False,
            openrouter_api_key="",
        )
        monkeypatch.setattr(rag_tutor, "settings", offline_cfg)

        chat_resp = await client.post(
            "/api/v1/tutor/chat",
            json={
                "node_slug": "python-backend-core",
                "unit_type": "worked_example",
                "focus_term": ": str / -> dict",
                "question": "Se eu passar um número em vez de str no Python puro, dá erro na hora?",
                "history": [],
            },
        )
        assert chat_resp.status_code == 200
        data = chat_resp.json()
        assert data["provider"] == "deterministic_rag"
        assert data["socratic_mode"] is False
        assert len(data["mcp_tools_used"]) == 3
        assert len(data["citations"]) >= 1
        assert data["citations"][0]["slug"] == "py312-type-hints-annotations"
        assert "Python 3.12" in data["citations"][0]["source_name"]

        # 3. Verify simulated local Ollama Qwen3 8B + Socratic mode on evaluative stage
        async def fake_ollama_chat(messages, cfg):  # type: ignore[no-untyped-def]
            assert any("MODO SOCRÁTICO ATIVO" in m["content"] for m in messages)
            return (
                "No Python puro, `: str` é uma anotação de tipo e não trava em runtime, "
                "mas o FastAPI valida automaticamente e devolve HTTP 422.",
                "qwen3:8b",
            )

        monkeypatch.setattr(rag_tutor, "_try_ollama_chat", fake_ollama_chat)

        socratic_resp = await client.post(
            "/api/v1/tutor/chat",
            json={
                "node_slug": "developer-ecosystem",
                "unit_type": "faded_example",
                "focus_term": "def ...:",
                "question": "Me explica como funciona o def com parâmetros?",
                "history": [
                    {"role": "user", "content": "O que é def?"},
                    {"role": "assistant", "content": "def cria uma função reutilizável."},
                ],
            },
        )
        assert socratic_resp.status_code == 200
        s_data = socratic_resp.json()
        assert s_data["provider"] == "ollama_local"
        assert s_data["model_used"] == "qwen3:8b"
        assert s_data["socratic_mode"] is True
        assert "422" in s_data["answer"]

        # 4. Verify short greeting does not dump unrelated DNS RFC docs
        monkeypatch.setattr(rag_tutor, "settings", offline_cfg)
        monkeypatch.setattr(rag_tutor, "_try_ollama_chat", lambda *a, **kw: _async_none())
        greet_resp = await client.post(
            "/api/v1/tutor/chat",
            json={
                "node_slug": "web-real-life",
                "unit_type": "worked_example",
                "focus_term": None,
                "question": "olá",
                "history": [],
            },
        )
        assert greet_resp.status_code == 200
        g_data = greet_resp.json()
        assert "RFC 1034" not in g_data["answer"]
        assert "Olá" in g_data["answer"]

        # 5. Verify desktop mode surfaces HTTP 503 instead of silently dumping offline fallback
        desktop_cfg = Settings(
            bcl_desktop_mode=True,
            prefer_local_ollama=True,
            openrouter_api_key="",
        )
        monkeypatch.setattr(rag_tutor, "settings", desktop_cfg)
        fail_resp = await client.post(
            "/api/v1/tutor/chat",
            json={
                "node_slug": "web-real-life",
                "unit_type": "worked_example",
                "focus_term": None,
                "question": "olá",
                "history": [],
            },
        )
        assert fail_resp.status_code == 503


async def _async_none():
    return None


@pytest.mark.asyncio
async def test_blind_summary_evaluation_uses_mcp_and_rag(
    monkeypatch: pytest.MonkeyPatch,
    seeded_db: None,
) -> None:
    from uuid import uuid4
    from app.services import ai_grader

    transport = ASGITransport(app=app)
    offline_cfg = Settings(prefer_local_ollama=False, openrouter_api_key="")
    monkeypatch.setattr(ai_grader, "settings", offline_cfg)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"blindrag-{uuid4().hex[:8]}@backendlab.dev",
                "password": "Password123!",
                "name": "Blind RAG Tester",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        eval_resp = await client.post(
            "/api/v1/study/evaluate-summary",
            headers=headers,
            json={
                "node_slug": "web-real-life",
                "summary_text": (
                    "O aplicativo no celular é o cliente que mostra a tela e faz o pedido. "
                    "O servidor backend recebe o pedido, aplica as regras de negócio como conferir o estoque "
                    "e consulta o banco de dados onde os produtos ficam salvos de forma permanente."
                ),
                "confidence_level": "medium",
            },
        )
        assert eval_resp.status_code == 200
        body = eval_resp.json()
        assert len(body["mcp_tools_used"]) == 3
        assert "search_official_docs" in body["mcp_tools_used"]
        assert len(body["rag_citations"]) >= 1
        assert body["score"] > 0.5


@pytest.mark.asyncio
async def test_dynamic_pretest_generation_and_hmac_grading(
    monkeypatch: pytest.MonkeyPatch,
    seeded_db: None,
) -> None:
    from uuid import uuid4
    from app.services import pretest_generator

    transport = ASGITransport(app=app)
    offline_cfg = Settings(prefer_local_ollama=False, openrouter_api_key="")
    monkeypatch.setattr(pretest_generator, "settings", offline_cfg)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"pregen-{uuid4().hex[:8]}@backendlab.dev",
                "password": "Password123!",
                "name": "Pretest Generator Tester",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        cycle = (
            await client.get("/api/v1/study/web-real-life/units", headers=headers)
        ).json()
        pretest_unit = next(
            u for u in cycle["units"] if u["unit_type"] == "pretest"
        )

        # Generate a shuffled/dynamic pretest variant
        gen_resp = await client.post(
            "/api/v1/study/pretest/generate",
            headers=headers,
            json={"unit_id": pretest_unit["id"], "avoid_prompts": []},
        )
        assert gen_resp.status_code == 200
        gen = gen_resp.json()
        assert len(gen["questions"]) == 3
        assert gen["variant_token"]
        assert len(gen["mcp_tools_used"]) == 3

        # Submit answers using variant_token and verify stateless HMAC grading works
        submitted = {q["id"]: q["options"][0]["id"] for q in gen["questions"]}
        att_resp = await client.post(
            f"/api/v1/study/units/{pretest_unit['id']}/attempts",
            headers=headers,
            json={
                "user_answer": {
                    "answers": submitted,
                    "variant_token": gen["variant_token"],
                },
                "confidence_level": "medium",
            },
        )
        assert att_resp.status_code == 201
        att = att_resp.json()
        assert att["feedback"]["theory_unlocked"] is True
        assert len(att["feedback"]["questions"]) == 3


@pytest.mark.asyncio
async def test_tutor_sse_streaming_endpoint_and_doubt_tracking(
    monkeypatch: pytest.MonkeyPatch,
    seeded_db: None,
) -> None:
    import json as _json
    from uuid import uuid4

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"ssetutor-{uuid4().hex[:8]}@backendlab.dev",
                "password": "Password123!",
                "name": "SSE Tutor Learner",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        # 1. Mock Ollama streaming tokens incrementally
        ollama_cfg = Settings(
            bcl_desktop_mode=True,
            prefer_local_ollama=True,
            ollama_base_url="http://localhost:11434",
            ollama_chat_model="qwen3:8b",
            openrouter_api_key="",
        )
        monkeypatch.setattr(rag_tutor, "settings", ollama_cfg)

        async def fake_resolve_model(base_url: str, preferred: str) -> str:
            return "qwen3:8b"

        async def fake_iter_deltas(messages, model_name, cfg):  # type: ignore[no-untyped-def]
            for piece in ["O operador ", "`<=>` ", "mede distância de cosseno."]:
                yield piece

        monkeypatch.setattr(rag_tutor, "resolve_ollama_chat_model", fake_resolve_model)
        monkeypatch.setattr(rag_tutor, "_iter_ollama_tutor_deltas", fake_iter_deltas)

        stream_resp = await client.post(
            "/api/v1/tutor/chat/stream",
            headers=headers,
            json={
                "node_slug": "embeddings-pgvector-rag",
                "unit_type": "worked_example",
                "focus_term": "<=> (Cosine Distance)",
                "question": "Por que ordenamos <=> com ASC e não DESC?",
                "history": [],
            },
        )
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers["content-type"]

        events = [
            _json.loads(block.removeprefix("data:").strip())
            for block in stream_resp.text.split("\n\n")
            if block.strip().startswith("data:")
        ]
        event_types = [e["type"] for e in events]
        assert event_types[0] == "meta"
        assert event_types[-1] == "done"
        assert event_types.count("delta") == 3
        assert events[0]["provider"] == "ollama_local"
        assert any(c["slug"] == "pgvector-embeddings-hnsw-rag-security" for c in events[0]["citations"])
        assert events[-1]["answer"] == "O operador `<=>` mede distância de cosseno."

        # Verify doubt was persisted in /api/v1/doubts
        doubts_resp = await client.get("/api/v1/doubts", headers=headers)
        assert doubts_resp.status_code == 200
        assert len(doubts_resp.json()["top_weaknesses"]) >= 1

        # 2. Verify desktop mode surfaces HTTP 503 when Ollama is unreachable
        async def fake_resolve_none(base_url: str, preferred: str):
            return None

        monkeypatch.setattr(rag_tutor, "resolve_ollama_chat_model", fake_resolve_none)
        fail_stream = await client.post(
            "/api/v1/tutor/chat/stream",
            headers=headers,
            json={
                "node_slug": "web-real-life",
                "unit_type": "worked_example",
                "focus_term": None,
                "question": "Me explica servidor?",
                "history": [],
            },
        )
        assert fail_stream.status_code == 503




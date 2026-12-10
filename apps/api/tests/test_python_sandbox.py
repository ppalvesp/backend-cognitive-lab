from httpx import AsyncClient
import pytest

from app.services.python_sandbox import run_python_in_sandbox


@pytest.mark.asyncio
async def test_python_sandbox_executes_variables_and_zero_arg_functions(
    api_client: AsyncClient,
) -> None:
    # 1. Phase 0.1 variable calculation preview
    resp_vars = await api_client.post(
        "/api/v1/study/run-python",
        json={
            "code": (
                "valor_do_pix = 40\n"
                "saldo_no_banco = 100\n"
                "novo_saldo = saldo_no_banco - valor_do_pix\n"
                "saldo_no_banco = novo_saldo\n"
                'resposta_do_servidor = "Pix aprovado com sucesso!"'
            )
        },
    )
    assert resp_vars.status_code == 200
    data = resp_vars.json()
    assert data["ok"] is True
    assert data["error"] is None
    joined_state = "\n".join(data["state_preview"])
    assert "saldo_no_banco = 60" in joined_state
    assert "Pix aprovado com sucesso!" in joined_state

    # 2. Phase 0.3 zero-argument function auto-preview
    resp_fn = await api_client.post(
        "/api/v1/study/run-python",
        json={
            "code": (
                "def consultar_status():\n"
                '    return {"status": "online"}\n'
            )
        },
    )
    assert resp_fn.status_code == 200
    fn_data = resp_fn.json()
    assert fn_data["ok"] is True
    assert "consultar_status() -> {'status': 'online'}" in "\n".join(fn_data["state_preview"])

    # 3. Unfilled blank detection
    resp_blank = await api_client.post(
        "/api/v1/study/run-python",
        json={"code": "x = ___BLANK_1___ + 10"},
    )
    assert resp_blank.status_code == 200
    assert resp_blank.json()["ok"] is False
    assert "lacunas" in resp_blank.json()["error"].lower()


@pytest.mark.asyncio
async def test_python_sandbox_blocks_dangerous_ast_and_kills_infinite_loops() -> None:
    # 1. Block OS / filesystem / socket imports and dunder escapes
    for malicious in (
        "import os\nos.listdir('.')",
        "import subprocess\nsubprocess.run(['dir'])",
        "open('/etc/passwd').read()",
        "eval('2 + 2')",
        "().__class__.__bases__[0].__subclasses__()",
    ):
        res = await run_python_in_sandbox(malicious, timeout_seconds=1.0)
        assert res["ok"] is False
        assert res["error"] is not None

    # 2. Kill infinite loop safely within timeout
    loop_res = await run_python_in_sandbox("while True:\n    pass", timeout_seconds=0.4)
    assert loop_res["ok"] is False
    assert "tempo limite" in str(loop_res["error"]).lower()


@pytest.mark.asyncio
async def test_python_sandbox_assertions_and_faded_equivalence_credit(
    seeded_db: None,
    api_client: AsyncClient,
) -> None:
    auth_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "name": "Sandbox Tester",
            "email": "sandbox_equiv@example.com",
            "password": "Password123!",
            "experience_level": "zero",
        },
    )
    assert auth_resp.status_code in (200, 201)
    token = auth_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    units_resp = await api_client.get("/api/v1/study/web-real-life/units", headers=headers)
    assert units_resp.status_code == 200
    faded_unit = next(
        u for u in units_resp.json()["units"] if u["unit_type"] == "faded_example"
    )
    faded_id = faded_unit["id"]

    # 1. Live assertions via POST /api/v1/study/run-python with unit_id
    run_resp = await api_client.post(
        "/api/v1/study/run-python",
        json={
            "unit_id": faded_id,
            "code": (
                "valor_do_pix = 40\n"
                "saldo_no_banco = 100\n"
                "novo_saldo = (saldo_no_banco) - valor_do_pix\n"
                "saldo_no_banco = (novo_saldo)\n"
                "resposta_do_servidor = 'Pix aprovado com sucesso!'"
            ),
        },
    )
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    assert run_data["ok"] is True
    assert run_data["equivalence_passed"] is True
    assert len(run_data["assertions"]) >= 3
    assert all(item["passed"] is True for item in run_data["assertions"])

    # 2. Functional equivalence credit on attempt submission even when blanks use parentheses
    attempt_eq = await api_client.post(
        f"/api/v1/study/units/{faded_id}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "blanks": {
                    "blank_1": "(saldo_no_banco)",
                    "blank_2": "(novo_saldo)",
                    "blank_3": "=",
                }
            },
            "confidence_level": "high",
        },
    )
    assert attempt_eq.status_code == 201
    eq_body = attempt_eq.json()
    assert eq_body["is_correct"] is True
    assert eq_body["score"] == 1.0
    assert eq_body["feedback"].get("equivalence_verified") is True

    # 3. Wrong numeric output must NOT receive equivalence credit
    attempt_wrong = await api_client.post(
        f"/api/v1/study/units/{faded_id}/attempts",
        headers=headers,
        json={
            "user_answer": {
                "blanks": {
                    "blank_1": "50",
                    "blank_2": "novo_saldo",
                    "blank_3": "=",
                }
            },
            "confidence_level": "medium",
        },
    )
    assert attempt_wrong.status_code == 201
    assert attempt_wrong.json()["score"] < 1.0


@pytest.mark.asyncio
async def test_sql_sandbox_executes_queries_constraints_and_blocks_unsafe_statements(
    api_client: AsyncClient,
) -> None:
    # 1. Relational INNER JOIN over pre-seeded tables
    join_resp = await api_client.post(
        "/api/v1/study/run-sql",
        json={
            "sql": (
                "SELECT u.nome, p.valor_centavos "
                "FROM pedidos p "
                "INNER JOIN usuarios u ON u.id = p.usuario_id "
                "WHERE p.pago = TRUE "
                "ORDER BY p.valor_centavos DESC;"
            )
        },
    )
    assert join_resp.status_code == 200
    join_data = join_resp.json()
    assert join_data["ok"] is True
    assert join_data["columns"] == ["nome", "valor_centavos"]
    assert len(join_data["rows"]) == 2
    assert join_data["rows"][0][0] == "Ana Souza"

    # 2. Reproduction of Phase 2.1 Debug Challenge bug (UPDATE without WHERE affects all 3 rows)
    bug_resp = await api_client.post(
        "/api/v1/study/run-sql",
        json={"sql": "UPDATE produtos SET preco_centavos = 19900;"},
    )
    assert bug_resp.status_code == 200
    bug_data = bug_resp.json()
    assert bug_data["ok"] is True
    assert bug_data["rows_affected"] == 3
    assert len(bug_data["rows"]) == 3

    # 3. CHECK constraint enforcement
    chk_resp = await api_client.post(
        "/api/v1/study/run-sql",
        json={
            "sql": "INSERT INTO produtos (id, nome, preco_centavos) VALUES (99, 'Invalido', -10);"
        },
    )
    assert chk_resp.status_code == 200
    assert chk_resp.json()["ok"] is False
    assert "constraint" in chk_resp.json()["error"].lower()

    # 4. Block unsafe SQLite commands
    blocked_resp = await api_client.post(
        "/api/v1/study/run-sql",
        json={"sql": "ATTACH DATABASE 'hack.db' AS ext;"},
    )
    assert blocked_resp.status_code == 200
    assert blocked_resp.json()["ok"] is False
    assert "bloqueado" in blocked_resp.json()["error"].lower()

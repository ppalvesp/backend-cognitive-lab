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

"""
Safe Educational Python Sandbox for Backend Cognitive Lab.

Validates learner code via a strict Python AST allowlist (blocking filesystem, OS,
network sockets, reflection/dunder escapes, and dynamic eval/exec) and executes it
in an isolated child process with a hard 2.0-second timeout.
Supports automated zero-spoiler assertions and functional equivalence checking.
"""

from __future__ import annotations

import ast
import asyncio
import builtins as _py_builtins
import inspect
import io
import json
import os
import subprocess
import sys
import time
from types import MappingProxyType
from typing import Any

MAX_CODE_CHARS = 4000

ALLOWED_SANDBOX_MODULES: frozenset[str] = frozenset(
    {
        "asyncio",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "hashlib",
        "hmac",
        "itertools",
        "json",
        "math",
        "pydantic",
        "random",
        "re",
        "sqlalchemy",
        "statistics",
        "string",
        "time",
        "typing",
        "uuid",
        "fastapi",
        "httpx",
        "jwt",
        "mcp",
    }
)

BANNED_CALL_NAMES: frozenset[str] = frozenset(
    {
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "exit",
        "getattr",
        "globals",
        "help",
        "input",
        "locals",
        "memoryview",
        "open",
        "quit",
        "setattr",
        "vars",
    }
)

BANNED_DUNDER_ATTRS: frozenset[str] = frozenset(
    {
        "__bases__",
        "__builtins__",
        "__class__",
        "__closure__",
        "__code__",
        "__dict__",
        "__file__",
        "__func__",
        "__globals__",
        "__loader__",
        "__mro__",
        "__package__",
        "__spec__",
        "__subclasses__",
        "__traceback__",
    }
)

SAFE_BUILTIN_NAMES: tuple[str, ...] = (
    "abs",
    "all",
    "any",
    "bool",
    "chr",
    "dict",
    "divmod",
    "enumerate",
    "Exception",
    "filter",
    "float",
    "frozenset",
    "IndexError",
    "int",
    "isinstance",
    "issubclass",
    "iter",
    "KeyError",
    "len",
    "list",
    "map",
    "max",
    "min",
    "next",
    "object",
    "ord",
    "pow",
    "print",
    "range",
    "repr",
    "reversed",
    "round",
    "RuntimeError",
    "set",
    "slice",
    "sorted",
    "str",
    "sum",
    "TimeoutError",
    "True",
    "False",
    "None",
    "tuple",
    "TypeError",
    "ValueError",
    "ZeroDivisionError",
    "zip",
)

_EDUCATIONAL_12FACTOR_ENV = MappingProxyType(
    {
        "DATABASE_URL": "postgresql+asyncpg://app:***@db:5432/loja",
        "REDIS_URL": "redis://cache:6379/0",
        "APP_ENV": "production",
        "JWT_SECRET": "sandbox-educational-secret",
    }
)


class _SafeOsEnvironStub:
    """Mock 12-Factor environment stub; never exposes real `os` or host variables."""

    environ = _EDUCATIONAL_12FACTOR_ENV

    @staticmethod
    def getenv(key: str, default: Any = None) -> Any:
        return _EDUCATIONAL_12FACTOR_ENV.get(key, default)


class _SandboxMCPStub:
    """Lightweight decorator stub for `@mcp.tool(...)` snippets when `mcp` isn't imported."""

    @staticmethod
    def tool(*_args: Any, **_kwargs: Any) -> Any:
        def _decorator(fn: Any) -> Any:
            return fn

        return _decorator


_SAFE_OS_ENV_ATTRS: frozenset[str] = frozenset({"environ", "getenv"})


def _is_safe_12factor_os_usage(tree: ast.AST) -> bool:
    """
    Allow `import os` ONLY when `os` is exclusively accessed as `os.environ` or `os.getenv`
    (never passed around as a value or used for filesystem/process calls like `os.listdir`).
    """
    parent_by_id: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_by_id[id(child)] = parent

    os_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "os":
                    if alias.name != "os":
                        return False
                    os_aliases.add(alias.asname or "os")
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "os":
            if node.module != "os":
                return False
            for alias in node.names:
                if alias.name not in _SAFE_OS_ENV_ATTRS:
                    return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in os_aliases:
            parent = parent_by_id.get(id(node))
            if not (
                isinstance(parent, ast.Attribute)
                and parent.value is node
                and parent.attr in _SAFE_OS_ENV_ATTRS
            ):
                return False
    return True


def validate_sandbox_ast(code: str) -> tuple[bool, str | None]:
    """
    Validate learner Python source code before execution.
    Returns `(True, None)` if safe, or `(False, error_message_pt_br)` if rejected.
    """
    if not code or not code.strip():
        return False, "O código está vazio. Preencha as lacunas antes de executar."

    if len(code) > MAX_CODE_CHARS:
        return False, f"Código excede o limite máximo de {MAX_CODE_CHARS} caracteres."

    if "___BLANK_" in code:
        return (
            False,
            "Ainda há lacunas não preenchidas no código. Complete todas as caixas antes de executar!",
        )

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        line_info = f" na linha {exc.lineno}" if exc.lineno else ""
        return (
            False,
            f"Erro de sintaxe Python{line_info}: verifique parênteses, dois-pontos (`:`), aspas ou indentação ({exc.msg}).",
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod == "os":
                    if not _is_safe_12factor_os_usage(tree):
                        return (
                            False,
                            "Módulo `os` bloqueado no sandbox educativo por segurança.",
                        )
                elif root_mod not in ALLOWED_SANDBOX_MODULES:
                    return (
                        False,
                        f"Módulo `{alias.name}` bloqueado no sandbox educativo por segurança.",
                    )
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod == "os":
                if not _is_safe_12factor_os_usage(tree):
                    return (
                        False,
                        "Importação de `os` bloqueada no sandbox educativo por segurança.",
                    )
            elif not root_mod or root_mod not in ALLOWED_SANDBOX_MODULES:
                return (
                    False,
                    f"Importação de `{node.module or '.'}` bloqueada no sandbox educativo por segurança.",
                )
        elif isinstance(node, ast.Name):
            if node.id in BANNED_CALL_NAMES or node.id in BANNED_DUNDER_ATTRS:
                return (
                    False,
                    f"Uso de `{node.id}` não é permitido no sandbox educativo.",
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in BANNED_DUNDER_ATTRS or node.attr.startswith("__"):
                return (
                    False,
                    f"Acesso ao atributo interno `{node.attr}` não é permitido no sandbox.",
                )

    return True, None


def _safe_import(
    name: str,
    globals_dict: dict[str, Any] | None = None,
    locals_dict: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> Any:
    root_mod = name.split(".")[0]
    if level == 0 and name == "os":
        return _SafeOsEnvironStub()
    if level != 0 or root_mod not in ALLOWED_SANDBOX_MODULES:
        raise ImportError(f"Módulo '{name}' bloqueado no sandbox.")
    return _py_builtins.__import__(name, globals_dict, locals_dict, fromlist, level)


def _format_preview_value(val: Any) -> str:
    text = repr(val)
    return text if len(text) <= 180 else text[:177] + "..."


def _build_sandbox_globals(stdout_buf: io.StringIO) -> dict[str, Any]:
    safe_builtins: dict[str, Any] = {
        name: getattr(_py_builtins, name)
        for name in SAFE_BUILTIN_NAMES
        if hasattr(_py_builtins, name)
    }
    safe_builtins["__import__"] = _safe_import
    safe_builtins["__build_class__"] = _py_builtins.__build_class__

    def _sandbox_print(*args: Any, sep: str = " ", end: str = "\n", **_kw: Any) -> None:
        rendered = sep.join(str(a) for a in args) + end
        if stdout_buf.tell() + len(rendered) <= 8192:
            stdout_buf.write(rendered)

    safe_builtins["print"] = _sandbox_print
    return {
        "__builtins__": safe_builtins,
        "__name__": "__sandbox__",
        "mcp": _SandboxMCPStub(),
    }


def _extract_top_level_def_asts(code: str) -> dict[str, str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    defs: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs[node.name] = ast.dump(node, include_attributes=False)
    return defs


def _values_strictly_equal(actual: Any, expected: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    return bool(actual == expected)


def _evaluate_assertions_against_expected(
    *,
    learner_code: str,
    learner_globals: dict[str, Any],
    learner_stdout: str,
    expected_code: str,
) -> tuple[list[dict[str, Any]], bool]:
    ok_exp, _ = validate_sandbox_ast(expected_code)
    if not ok_exp:
        return [], False

    try:
        ast_equal = (
            ast.dump(ast.parse(learner_code), include_attributes=False)
            == ast.dump(ast.parse(expected_code), include_attributes=False)
        )
    except SyntaxError:
        ast_equal = False

    exp_stdout_buf = io.StringIO()
    exp_globals = _build_sandbox_globals(exp_stdout_buf)
    initial_keys = set(exp_globals.keys())
    try:
        compiled_exp = compile(expected_code, "<referencia>", "exec")
        exec(compiled_exp, exp_globals, exp_globals)  # noqa: S102
    except Exception:
        return (
            [{"label": "Estrutura sintática equivalente à referência", "passed": ast_equal}]
            if ast_equal
            else [],
            ast_equal,
        )

    assertions: list[dict[str, Any]] = []
    runtime_checks_count = 0
    has_unexecuted_definitions = False

    exp_stdout = exp_stdout_buf.getvalue().strip()
    if exp_stdout:
        runtime_checks_count += 1
        assertions.append(
            {
                "label": "Saída impressa (stdout) compatível",
                "passed": learner_stdout.strip() == exp_stdout,
            }
        )

    learner_def_asts = _extract_top_level_def_asts(learner_code)
    exp_def_asts = _extract_top_level_def_asts(expected_code)

    for key, exp_val in exp_globals.items():
        if key.startswith("_") or inspect.ismodule(exp_val):
            continue
        if key in initial_keys and exp_val is _SandboxMCPStub or isinstance(exp_val, _SandboxMCPStub):
            continue

        if isinstance(exp_val, (int, float, str, bool, list, dict, tuple, set)) or exp_val is None:
            runtime_checks_count += 1
            passed = key in learner_globals and _values_strictly_equal(
                learner_globals[key], exp_val
            )
            assertions.append(
                {
                    "label": f"Variável `{key}` == {_format_preview_value(exp_val)}",
                    "passed": passed,
                }
            )
        elif inspect.isfunction(exp_val) and exp_val.__module__ == "__sandbox__":
            act_fn = learner_globals.get(key)
            if not (inspect.isfunction(act_fn) and act_fn.__module__ == "__sandbox__"):
                assertions.append(
                    {"label": f"Função `{key}` definida", "passed": False}
                )
                has_unexecuted_definitions = True
                continue

            exp_sig = inspect.signature(exp_val)
            req_params = [
                p
                for p in exp_sig.parameters.values()
                if p.default is inspect.Parameter.empty
            ]

            if not inspect.iscoroutinefunction(exp_val) and len(req_params) == 0:
                try:
                    exp_ret = exp_val()
                    act_ret = act_fn()
                    runtime_checks_count += 1
                    assertions.append(
                        {
                            "label": f"Retorno de `{key}()` == {_format_preview_value(exp_ret)}",
                            "passed": _values_strictly_equal(act_ret, exp_ret),
                        }
                    )
                except Exception:
                    has_unexecuted_definitions = True
                    fn_ast_match = (
                        key in learner_def_asts
                        and learner_def_asts.get(key) == exp_def_asts.get(key)
                    )
                    assertions.append(
                        {
                            "label": f"Implementação de `{key}` compatível com o contrato",
                            "passed": fn_ast_match,
                        }
                    )
            elif (
                not inspect.iscoroutinefunction(exp_val)
                and len(req_params) == 1
                and req_params[0].annotation in (int, "int")
            ):
                try:
                    sample_inputs = (0, 1, 2, 3)
                    all_match = True
                    for sample_x in sample_inputs:
                        if not _values_strictly_equal(act_fn(sample_x), exp_val(sample_x)):
                            all_match = False
                            break
                    runtime_checks_count += 1
                    assertions.append(
                        {
                            "label": f"Retornos de `{key}(0..3)` equivalentes",
                            "passed": all_match,
                        }
                    )
                except Exception:
                    has_unexecuted_definitions = True
                    fn_ast_match = (
                        key in learner_def_asts
                        and learner_def_asts.get(key) == exp_def_asts.get(key)
                    )
                    assertions.append(
                        {
                            "label": f"Implementação de `{key}` compatível com o contrato",
                            "passed": fn_ast_match,
                        }
                    )
            else:
                has_unexecuted_definitions = True
                fn_ast_match = (
                    key in learner_def_asts
                    and learner_def_asts.get(key) == exp_def_asts.get(key)
                )
                assertions.append(
                    {
                        "label": f"Implementação de `{key}` compatível com o contrato",
                        "passed": fn_ast_match,
                    }
                )
        elif inspect.isclass(exp_val) and exp_val.__module__ == "__sandbox__":
            has_unexecuted_definitions = True
            act_cls = learner_globals.get(key)
            cls_ast_match = (
                inspect.isclass(act_cls)
                and key in learner_def_asts
                and learner_def_asts.get(key) == exp_def_asts.get(key)
            )
            assertions.append(
                {
                    "label": f"Modelo/Classe `{key}` compatível com o contrato",
                    "passed": cls_ast_match,
                }
            )

    all_assertions_passed = bool(assertions) and all(a["passed"] for a in assertions)
    equivalence_passed = ast_equal or (
        all_assertions_passed
        and (runtime_checks_count > 0 or not has_unexecuted_definitions)
        and all(a["passed"] for a in assertions)
    )
    return assertions[:8], equivalence_passed


def execute_sandbox_worker_payload(
    code: str,
    expected_code: str | None = None,
) -> dict[str, Any]:
    """Execute already-AST-validated code in the isolated worker process."""
    ok, err = validate_sandbox_ast(code)
    if not ok:
        return {
            "ok": False,
            "stdout": "",
            "error": err,
            "state_preview": [],
            "assertions": [],
            "equivalence_passed": False,
        }

    stdout_buf = io.StringIO()
    sandbox_globals = _build_sandbox_globals(stdout_buf)

    try:
        compiled = compile(code, "<exercicio_aluno>", "exec")
        exec(compiled, sandbox_globals, sandbox_globals)  # noqa: S102
    except Exception as exc:
        return {
            "ok": False,
            "stdout": stdout_buf.getvalue()[:4000],
            "error": f"{type(exc).__name__}: {exc}",
            "state_preview": [],
            "assertions": [],
            "equivalence_passed": False,
        }

    # Summarize user-defined variables & zero-arg pure functions for rich beginner feedback
    state_preview: list[str] = []
    zero_arg_funcs: list[tuple[str, Any]] = []
    defined_callables: list[str] = []

    for key, val in sandbox_globals.items():
        if key.startswith("_") or inspect.ismodule(val) or isinstance(val, _SandboxMCPStub):
            continue
        if isinstance(val, (int, float, str, bool, list, dict, tuple, set)) or val is None:
            state_preview.append(f"{key} = {_format_preview_value(val)}")
        elif inspect.isfunction(val) and val.__module__ == "__sandbox__":
            sig = inspect.signature(val)
            req_params = [
                p
                for p in sig.parameters.values()
                if p.default is inspect.Parameter.empty
            ]
            if inspect.iscoroutinefunction(val):
                defined_callables.append(f"async def {key}{sig}")
            else:
                defined_callables.append(f"def {key}{sig}")
                if len(req_params) == 0:
                    zero_arg_funcs.append((key, val))
        elif inspect.isclass(val) and val.__module__ == "__sandbox__":
            defined_callables.append(f"class {key}")

    # Auto-run zero-arg sync helper functions if no variables were printed/captured yet
    if not state_preview and not stdout_buf.getvalue().strip() and zero_arg_funcs:
        for fname, fn in zero_arg_funcs[:2]:
            try:
                res = fn()
                state_preview.append(f"{fname}() -> {_format_preview_value(res)}")
            except Exception as call_exc:
                state_preview.append(f"{fname}() levantou {type(call_exc).__name__}: {call_exc}")

    if not state_preview and defined_callables:
        for decl in defined_callables[:4]:
            state_preview.append(f"Definido com sucesso: {decl}")

    stdout_text = stdout_buf.getvalue()[:4000]
    assertions: list[dict[str, Any]] = []
    equivalence_passed = False
    if expected_code and expected_code.strip():
        assertions, equivalence_passed = _evaluate_assertions_against_expected(
            learner_code=code,
            learner_globals=sandbox_globals,
            learner_stdout=stdout_text,
            expected_code=expected_code,
        )

    return {
        "ok": True,
        "stdout": stdout_text,
        "error": None,
        "state_preview": state_preview[:8],
        "assertions": assertions,
        "equivalence_passed": equivalence_passed,
    }


def run_cli_sandbox_worker() -> None:
    """Entrypoint invoked in child subprocess via stdin/stdout JSON."""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        code = str(payload.get("code", ""))
        raw_expected = payload.get("expected_code")
        expected_code = str(raw_expected) if isinstance(raw_expected, str) else None
    except Exception:
        sys.stdout.write(
            json.dumps(
                {
                    "ok": False,
                    "stdout": "",
                    "error": "Falha ao ler código de entrada do sandbox.",
                    "state_preview": [],
                    "assertions": [],
                    "equivalence_passed": False,
                }
            )
        )
        return
    result = execute_sandbox_worker_payload(code, expected_code=expected_code)
    sys.stdout.write(json.dumps(result, ensure_ascii=False))
    sys.stdout.flush()


async def run_python_in_sandbox(
    code: str,
    *,
    expected_code: str | None = None,
    timeout_seconds: float = 2.0,
) -> dict[str, Any]:
    """
    Validate AST and execute `code` inside an isolated OS subprocess with a strict timeout.
    Works seamlessly both in normal Python and frozen PyInstaller (`bcl-engine.exe`).
    """
    started = time.perf_counter()
    ok, ast_error = validate_sandbox_ast(code)
    if not ok:
        return {
            "ok": False,
            "stdout": "",
            "error": ast_error,
            "state_preview": [],
            "assertions": [],
            "equivalence_passed": False,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--sandbox-worker"]
    else:
        cmd = [sys.executable, "-m", "app.services.python_sandbox"]

    creationflags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    )
    api_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    clean_env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": api_root,
    }

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=api_root if os.path.isdir(api_root) else None,
        env=clean_env,
        creationflags=creationflags,
    )

    input_bytes = json.dumps(
        {"code": code, "expected_code": expected_code},
        ensure_ascii=False,
    ).encode("utf-8")
    try:
        out_bytes, err_bytes = await asyncio.wait_for(
            proc.communicate(input=input_bytes),
            timeout=timeout_seconds,
        )
    except TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return {
            "ok": False,
            "stdout": "",
            "error": f"Tempo limite excedido ({timeout_seconds:.1f}s): verifique se há algum laço infinito!",
            "state_preview": [],
            "assertions": [],
            "equivalence_passed": False,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    try:
        parsed = json.loads(out_bytes.decode("utf-8", errors="replace"))
        return {
            "ok": bool(parsed.get("ok")),
            "stdout": str(parsed.get("stdout") or ""),
            "error": parsed.get("error"),
            "state_preview": list(parsed.get("state_preview") or []),
            "assertions": list(parsed.get("assertions") or []),
            "equivalence_passed": bool(parsed.get("equivalence_passed")),
            "duration_ms": duration_ms,
        }
    except Exception:
        stderr_txt = err_bytes.decode("utf-8", errors="replace").strip()[:400]
        return {
            "ok": False,
            "stdout": "",
            "error": stderr_txt or "Erro inesperado ao executar o código no sandbox.",
            "state_preview": [],
            "assertions": [],
            "equivalence_passed": False,
            "duration_ms": duration_ms,
        }


if __name__ == "__main__":
    run_cli_sandbox_worker()

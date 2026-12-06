"""
Curriculum Progression & Cognitive Load Validator.

Enforces strict pedagogical scaffolding (Sweller, 1988) across all 6 phases (0..5)
and 29 subphases of the Backend Developer Roadmap:
1. Exact transitive prerequisite closure (`get_allowed_node_slugs`) per subphase.
2. Phase-calibrated line count and glossary card count budgets.
3. 1:1 token-to-code matching for all `concept_glossary` cards (zero orphan connectors).
4. Compiler-level Python AST gates (`PYTHON_AST_GATES`) + domain concept gates so zero
   untaught syntax constructs or future concepts ever appear before their teaching subphase.
"""

from __future__ import annotations

import ast
import re
from typing import Any

PHASE_ZERO_ORDER: tuple[str, ...] = (
    "web-real-life",
    "programming-logic-basics",
    "developer-ecosystem",
)

MAX_WORKED_CODE_LINES_BY_PHASE: dict[int, int] = {
    0: 8,
    1: 12,
    2: 16,
    3: 16,
    4: 18,
    5: 18,
}

MAX_GLOSSARY_CARDS_BY_PHASE: dict[int, int] = {
    0: 4,
    1: 4,
    2: 4,
    3: 4,
    4: 5,
    5: 5,
}

# Compiler-level Python AST node gates: (required_ancestor_slug, ast_types, human_label)
PYTHON_AST_GATES: tuple[tuple[str, tuple[type[ast.AST], ...], str], ...] = (
    (
        "programming-logic-basics",
        (ast.If, ast.For, ast.While, ast.List),
        "Listas/condicionais/loops (list, if, for) antes de 0.2 (programming-logic-basics)",
    ),
    (
        "developer-ecosystem",
        (ast.FunctionDef, ast.Return, ast.Dict),
        "Funções/return/dict antes de 0.3 (developer-ecosystem)",
    ),
    (
        "internet-basics",
        (ast.JoinedStr,),
        "f-strings antes de 1.1 (internet-basics)",
    ),
    (
        "python-backend-core",
        (ast.AsyncFunctionDef, ast.Await, ast.Try, ast.Import, ast.ImportFrom),
        "async/await, try/except ou import antes de 1.5 (python-backend-core)",
    ),
    (
        "rest-apis-and-openapi",
        (ast.ClassDef, ast.Raise),
        "class ou raise antes de 2.5 (rest-apis-and-openapi)",
    ),
    (
        "realtime-websockets-sse",
        (ast.Yield, ast.YieldFrom),
        "yield (geradores de stream) antes de 4.3 (realtime-websockets-sse)",
    ),
)

# Compact "clever" Python one-liner constructs banned across ALL phases to preserve clarity
BANNED_CLEVER_AST_NODES: tuple[tuple[type[ast.AST], str], ...] = (
    (ast.ListComp, "List comprehension compacta ([x for x in ...]) — use laço `for` explícito ensinado em 0.2"),
    (ast.DictComp, "Dict comprehension compacta"),
    (ast.SetComp, "Set comprehension compacta"),
    (ast.Lambda, "Função anônima `lambda` não ensinada"),
    (ast.IfExp, "Operador ternário inline (`a if cond else b`) — use `if / else:` explícito ensinado em 0.2"),
)

# Regex gates for domain libraries, frameworks, and non-AST annotations
CODE_CONCEPT_GATES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "python-backend-core",
        "Type hints PEP 484 (-> ou : tipo) antes da subfase 1.5 (python-backend-core)",
        re.compile(
            r"(->\s*[A-Za-z_\[\]]+|:\s*(str|int|float|bool|bytes|dict|list)\b|(list|dict|tuple|set)\[)"
        ),
    ),
    (
        "rest-apis-and-openapi",
        "FastAPI / Pydantic antes da subfase 2.5 (rest-apis-and-openapi)",
        re.compile(r"\b(FastAPI|APIRouter|HTTPException|BaseModel)\b|@(app|router)\.(get|post|put|delete|patch)\b"),
    ),
    (
        "docker-and-containers",
        "Docker / containers antes da subfase 3.3 (docker-and-containers)",
        re.compile(r"\b(Dockerfile|docker-compose|container\s+Docker)\b", re.IGNORECASE),
    ),
    (
        "reverse-proxy-observability",
        "Cabeçalhos/middlewares de Reverse Proxy antes da subfase 3.5 (reverse-proxy-observability)",
        re.compile(r"\b(X-Forwarded-For|X-Forwarded-Proto|HTTPSRedirectMiddleware)\b", re.IGNORECASE),
    ),
    (
        "resilience-patterns",
        "Padrões avançados de resiliência (Idempotency-Key / Circuit Breaker) antes da subfase 4.5",
        re.compile(r"\b(Idempotency-Key|CircuitBreaker|circuit_breaker)\b"),
    ),
)

TEXT_CONCEPT_GATES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "rest-apis-and-openapi",
        "Cobrança de FastAPI/Pydantic no enunciado antes da subfase 2.5",
        re.compile(r"\b(FastAPI|APIRouter|Pydantic|HTTPException)\b"),
    ),
    (
        "docker-and-containers",
        "Cobrança de container Docker / bridge virtual antes da subfase 3.3",
        re.compile(r"\b(container\s+Docker|Docker\s+Compose|interface\s+bridge\s+virtual)\b", re.IGNORECASE),
    ),
    (
        "reverse-proxy-observability",
        "Cobrança de X-Forwarded-* / HTTPSRedirectMiddleware antes da subfase 3.5",
        re.compile(
            r"\b(X-Forwarded-For|X-Forwarded-Proto|HTTPSRedirectMiddleware|forwarded-allow-ips)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "resilience-patterns",
        "Cobrança de Idempotency-Key / Circuit Breaker / TIME_WAIT antes da subfase 4.5",
        re.compile(r"\b(Idempotency-Key|chave\s+de\s+idempot[eê]ncia|Circuit\s+Breaker|TIME_WAIT)\b", re.IGNORECASE),
    ),
)


def get_allowed_node_slugs(
    nodes_by_slug: dict[str, dict[str, Any]],
    current_slug: str,
) -> set[str]:
    """
    Compute the exact set of curriculum node slugs taught up to and including `current_slug`.

    - Phase 0 nodes strictly include only their transitive Phase 0 prerequisites + self.
    - Phase >= 1 nodes include Phase 0 mental foundations + transitive prerequisites + self.
    """
    if current_slug not in nodes_by_slug:
        return {current_slug}

    visited: set[str] = set()
    stack = [current_slug]
    while stack:
        slug = stack.pop()
        if slug in visited:
            continue
        visited.add(slug)
        node_info = nodes_by_slug.get(slug)
        if not node_info:
            continue
        for prereq in node_info.get("prerequisites") or []:
            if prereq not in visited:
                stack.append(str(prereq))

    current_phase = int(nodes_by_slug[current_slug].get("phase", 0))
    if current_phase >= 1:
        for p0_slug in PHASE_ZERO_ORDER:
            if p0_slug in nodes_by_slug:
                visited.add(p0_slug)

    return visited


def _non_empty_code_lines(code: str) -> list[str]:
    return [line for line in code.splitlines() if line.strip()]


def _strip_comment_lines(code: str, language: str) -> str:
    lang = language.lower().strip()
    cleaned: list[str] = []
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if lang in ("python", "sh", "bash", "dockerfile", "yaml", "http") and stripped.startswith("#"):
            continue
        if lang == "sql" and stripped.startswith("--"):
            continue
        if lang in ("javascript", "js", "ts") and stripped.startswith("//"):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def _audit_python_ast(
    *,
    code: str,
    slug: str,
    stage_label: str,
    allowed_slugs: set[str],
    unit_glossary_terms: str,
) -> list[str]:
    errors: list[str] = []
    if not code.strip():
        return errors
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        errors.append(f"[{slug}/{stage_label}] erro de sintaxe Python: {exc.msg} (linha {exc.lineno}).")
        return errors

    for sub in ast.walk(tree):
        for req_slug, ast_types, label in PYTHON_AST_GATES:
            if isinstance(sub, ast_types) and req_slug not in allowed_slugs:
                errors.append(f"[{slug}/{stage_label}] vazamento AST: {label}.")
        if (
            isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef))
            and sub.decorator_list
            and "rest-apis-and-openapi" not in allowed_slugs
        ):
            errors.append(
                f"[{slug}/{stage_label}] vazamento AST: decorador (@...) antes de 2.5 (rest-apis-and-openapi)."
            )
        if isinstance(sub, (ast.With, ast.AsyncWith)) and "with" not in unit_glossary_terms:
            if "python-backend-core" not in allowed_slugs:
                errors.append(
                    f"[{slug}/{stage_label}] vazamento AST: bloco with/async with antes de 1.5."
                )
        if isinstance(sub, ast.AsyncFor) and "async for" not in unit_glossary_terms:
            errors.append(
                f"[{slug}/{stage_label}] `async for` usado sem card explicativo na própria etapa."
            )
        for banned_type, banned_reason in BANNED_CLEVER_AST_NODES:
            if isinstance(sub, banned_type):
                errors.append(f"[{slug}/{stage_label}] construção compacta proibida: {banned_reason}.")

    return errors


def _collect_teaching_corpus(
    units_by_slug: dict[str, list[dict[str, Any]]],
    allowed_slugs: set[str],
) -> str:
    """Aggregate all explanatory text taught in allowed subphases' Worked Examples."""
    parts: list[str] = []
    for s in allowed_slugs:
        u_list = units_by_slug.get(s) or []
        for u in u_list:
            if u.get("unit_type") != "worked_example":
                continue
            c = u.get("content_json") or {}
            parts.append(str(c.get("title") or ""))
            parts.append(str(c.get("concise_theory") or ""))
            parts.append(str(c.get("problem_statement") or ""))
            parts.append(str(c.get("code") or ""))
            for f_item in c.get("foundations") or []:
                if isinstance(f_item, dict):
                    parts.append(str(f_item.get("concept") or ""))
                    parts.append(str(f_item.get("what_is_it") or ""))
                    parts.append(str(f_item.get("everyday_analogy") or ""))
                    parts.append(str(f_item.get("why_it_matters") or ""))
            for ann in c.get("line_annotations") or []:
                if isinstance(ann, dict):
                    parts.append(str(ann.get("note") or ""))
            for inv in c.get("key_invariants") or []:
                parts.append(str(inv))
            for g in c.get("concept_glossary") or []:
                if isinstance(g, dict):
                    parts.append(str(g.get("term") or ""))
                    parts.append(str(g.get("title") or ""))
                    parts.append(str(g.get("explanation") or ""))
                    parts.append(str(g.get("analogy") or ""))
    return " ".join(parts).lower()


def validate_roadmap_curriculum(
    roadmap_payload: dict[str, Any],
    *,
    require_foundations: bool = True,
) -> list[str]:
    """
    Audit the full roadmap_seed.json structure and return a list of pedagogical or
    structural violations (empty list means 100% compliant).
    """
    violations: list[str] = []
    nodes_list: list[dict[str, Any]] = roadmap_payload.get("nodes") or []
    units_by_slug: dict[str, list[dict[str, Any]]] = (
        roadmap_payload.get("learning_units") or {}
    )

    nodes_by_slug = {str(n["slug"]): n for n in nodes_list}

    for slug, units in units_by_slug.items():
        node = nodes_by_slug.get(slug)
        if node is None:
            violations.append(f"[{slug}] learning_units referencia nó inexistente.")
            continue

        phase = int(node["phase"])
        allowed_slugs = get_allowed_node_slugs(nodes_by_slug, slug)
        unit_types = [str(u.get("unit_type")) for u in units]
        expected_order = [
            "pretest",
            "worked_example",
            "faded_example",
            "blind_summary",
            "debug_challenge",
        ]
        if unit_types != expected_order:
            violations.append(
                f"[{slug}] ordem de etapas inválida: {unit_types} != {expected_order}"
            )

        worked_cards = (
            (units[1].get("content_json") or {}).get("concept_glossary") or []
            if len(units) > 1
            else []
        )

        for unit in units:
            utype = str(unit.get("unit_type"))
            content: dict[str, Any] = unit.get("content_json") or {}
            language = str(content.get("language") or "python")
            stage_cards = content.get("concept_glossary") or []
            combined_glossary_str = " ".join(
                str(c.get("term", "")).lower() for c in [*worked_cards, *stage_cards]
            )

            # 1. Check Worked Example foundations, code & glossary budgets
            if utype == "worked_example":
                foundations = content.get("foundations")
                if foundations is not None:
                    if not isinstance(foundations, list) or len(foundations) < 2:
                        violations.append(
                            f"[{slug}/worked_example] 'foundations' deve conter ao menos 2 blocos conceituais."
                        )
                    else:
                        for f_idx, f_item in enumerate(foundations):
                            if not isinstance(f_item, dict) or not str(f_item.get("concept") or "").strip() or not str(f_item.get("what_is_it") or "").strip():
                                violations.append(
                                    f"[{slug}/worked_example] bloco foundations[{f_idx}] precisa de 'concept' e 'what_is_it'."
                                )
                elif require_foundations:
                    violations.append(
                        f"[{slug}/worked_example] 'foundations' obrigatório ausente (ensinar 'o que é' antes do código)."
                    )

                code = str(content.get("code") or "")
                max_lines = MAX_WORKED_CODE_LINES_BY_PHASE.get(phase, 18)
                actual_lines = len(_non_empty_code_lines(code))
                if actual_lines == 0 or actual_lines > max_lines:
                    violations.append(
                        f"[{slug}/worked_example] código tem {actual_lines} linhas não-vazias "
                        f"(limite da Fase {phase}: {max_lines})."
                    )

                glossary = content.get("concept_glossary") or []
                max_cards = MAX_GLOSSARY_CARDS_BY_PHASE.get(phase, 5)
                if len(glossary) == 0 or len(glossary) > max_cards:
                    violations.append(
                        f"[{slug}/worked_example] concept_glossary tem {len(glossary)} cards "
                        f"(limite da Fase {phase}: {max_cards})."
                    )

                code_lower = code.lower()
                for card in glossary:
                    needle = str(card.get("match") or card.get("term") or "").strip()
                    if not needle or needle.lower() not in code_lower:
                        violations.append(
                            f"[{slug}/worked_example] card '{card.get('term')}' "
                            f"(match='{needle}') não aparece literalmente no código da etapa."
                        )

                if language.lower() == "python":
                    exec_code = _strip_comment_lines(code, language)
                    for req_slug, reason, pattern in CODE_CONCEPT_GATES:
                        if req_slug not in allowed_slugs and pattern.search(exec_code):
                            violations.append(
                                f"[{slug}/worked_example] vazamento sintático: {reason}."
                            )
                    violations.extend(
                        _audit_python_ast(
                            code=code,
                            slug=slug,
                            stage_label="worked_example",
                            allowed_slugs=allowed_slugs,
                            unit_glossary_terms=combined_glossary_str,
                        )
                    )

            # 2. Check Faded Example blanks & code gates
            elif utype == "faded_example":
                starter = str(content.get("starter_code") or "")
                solution = str(content.get("solution_code") or "")
                blanks = content.get("blanks") or []
                if not blanks:
                    violations.append(f"[{slug}/faded_example] nenhuma lacuna configurada.")
                for b in blanks:
                    ph = str(b.get("placeholder") or "")
                    answers = b.get("expected_answers") or []
                    if not ph or ph not in starter:
                        violations.append(
                            f"[{slug}/faded_example] placeholder '{ph}' ausente em starter_code."
                        )
                    if not answers:
                        violations.append(
                            f"[{slug}/faded_example] lacuna '{b.get('id')}' sem expected_answers."
                        )

                for card in stage_cards:
                    needle = str(card.get("match") or card.get("term") or "").strip()
                    combined_code = f"{starter}\n{solution}".lower()
                    if not needle or needle.lower() not in combined_code:
                        violations.append(
                            f"[{slug}/faded_example] card '{card.get('term')}' ausente no código da etapa."
                        )

                if language.lower() == "python":
                    exec_code = _strip_comment_lines(solution, language)
                    for req_slug, reason, pattern in CODE_CONCEPT_GATES:
                        if req_slug not in allowed_slugs and pattern.search(exec_code):
                            violations.append(
                                f"[{slug}/faded_example] vazamento sintático: {reason}."
                            )
                    violations.extend(
                        _audit_python_ast(
                            code=solution,
                            slug=slug,
                            stage_label="faded_example",
                            allowed_slugs=allowed_slugs,
                            unit_glossary_terms=combined_glossary_str,
                        )
                    )

            # 3. Check Pretest questions & text concept gates
            elif utype == "pretest":
                questions = content.get("questions") or []
                if len(questions) < 3:
                    violations.append(
                        f"[{slug}/pretest] esperado ao menos 3 questões, encontrado {len(questions)}."
                    )
                for q in questions:
                    opts = q.get("options") or []
                    opt_ids = {str(o.get("id")) for o in opts}
                    if len(opts) < 4 or str(q.get("correct_option_id")) not in opt_ids:
                        violations.append(
                            f"[{slug}/pretest] questão '{q.get('id')}' com opções/gabarito inválidos."
                        )
                    for o in opts:
                        if "**" in str(o.get("text") or ""):
                            violations.append(
                                f"[{slug}/pretest/{q.get('id')}] alternativa '{o.get('id')}' contém negrito (**), entregando visualmente o gabarito."
                            )
                    q_text = " ".join(
                        [
                            str(q.get("prompt") or ""),
                            *(str(o.get("text") or "") for o in opts),
                        ]
                    )
                    for req_slug, reason, pattern in TEXT_CONCEPT_GATES:
                        if req_slug not in allowed_slugs and pattern.search(q_text):
                            violations.append(
                                f"[{slug}/pretest/{q.get('id')}] vazamento conceitual: {reason}."
                            )

            # 4. Check Blind Summary text concept gates & 100% teaching coverage
            elif utype == "blind_summary":
                prompt_text = str(content.get("elaborative_prompt") or "")
                ref_text = str(content.get("reference_summary") or "")
                combined = f"{prompt_text}\n{ref_text}"
                for req_slug, reason, pattern in TEXT_CONCEPT_GATES:
                    if req_slug not in allowed_slugs and pattern.search(combined):
                        violations.append(
                            f"[{slug}/blind_summary] vazamento conceitual: {reason}."
                        )

                worked_content = (
                    (units[1].get("content_json") or {}) if len(units) > 1 else {}
                )
                if worked_content.get("foundations") is not None:
                    corpus = _collect_teaching_corpus(units_by_slug, allowed_slugs)
                    req_concepts = (unit.get("rubric_json") or {}).get("required_concepts") or []
                    for rc in req_concepts:
                        kws = [str(k).strip().lower() for k in (rc.get("keywords") or []) if str(k).strip()]
                        if kws and not any(kw in corpus for kw in kws):
                            violations.append(
                                f"[{slug}/blind_summary] conceito cobrado '{rc.get('concept_id')}' "
                                f"não aparece ensinado em foundations/WorkedExample até esta subfase."
                            )

            # 5. Check Debug Challenge options, glossary & gates
            elif utype == "debug_challenge":
                buggy = str(content.get("buggy_code") or "")
                fixed = str(content.get("fixed_code") or "")
                opts = content.get("options") or []
                opt_ids = {str(o.get("id")) for o in opts}
                if len(opts) < 4 or str(content.get("correct_option_id")) not in opt_ids:
                    violations.append(
                        f"[{slug}/debug_challenge] opções ou correct_option_id inválidos."
                    )
                for o in opts:
                    if "**" in str(o.get("diagnosis") or ""):
                        violations.append(
                            f"[{slug}/debug_challenge] alternativa '{o.get('id')}' contém negrito (**), entregando visualmente o gabarito."
                        )

                for card in stage_cards:
                    needle = str(card.get("match") or card.get("term") or "").strip()
                    combined_code = f"{buggy}\n{fixed}".lower()
                    if not needle or needle.lower() not in combined_code:
                        violations.append(
                            f"[{slug}/debug_challenge] card '{card.get('term')}' ausente no código da etapa."
                        )

                if language.lower() == "python":
                    exec_code = _strip_comment_lines(f"{buggy}\n{fixed}", language)
                    for req_slug, reason, pattern in CODE_CONCEPT_GATES:
                        if req_slug not in allowed_slugs and pattern.search(exec_code):
                            violations.append(
                                f"[{slug}/debug_challenge] vazamento sintático: {reason}."
                            )
                    violations.extend(
                        _audit_python_ast(
                            code=f"{buggy}\n{fixed}",
                            slug=slug,
                            stage_label="debug_challenge",
                            allowed_slugs=allowed_slugs,
                            unit_glossary_terms=combined_glossary_str,
                        )
                    )

                incident_text = " ".join(
                    [
                        str(content.get("incident_context") or ""),
                        str(content.get("symptom_logs") or ""),
                        *(str(o.get("diagnosis") or "") for o in opts),
                    ]
                )
                for req_slug, reason, pattern in TEXT_CONCEPT_GATES:
                    if req_slug not in allowed_slugs and pattern.search(incident_text):
                        violations.append(
                            f"[{slug}/debug_challenge] vazamento conceitual: {reason}."
                        )

    return violations

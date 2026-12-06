"""
Model Context Protocol (MCP) Server for Backend Cognitive Lab.

Exposes structured tools so local models (e.g. Qwen3 8B via Ollama) and external
MCP clients can inspect the learner's active code stage, allowed subphase vocabulary
(via transitive roadmap prerequisites), and official stack documentation indexed in
PostgreSQL + pgvector without hallucinating or leaking future concepts.

Run standalone over stdio:
    python -m app.mcp_server
"""

from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import AsyncSessionLocal
from app.models.roadmap import LearningUnit, RoadmapNode
from app.services.curriculum_validator import get_allowed_node_slugs
from app.services.rag_retriever import hybrid_retrieve_docs
from app.services.summary_rag import get_carbon_playbook_rules, retrieve_gold_exemplars

mcp = MCPServer("backend-cognitive-lab-mcp")

EVALUATIVE_STAGES = frozenset({"faded_example", "blind_summary", "debug_challenge"})


async def tool_get_active_study_context(
    session: AsyncSession,
    *,
    node_slug: str,
    unit_type: str = "worked_example",
    focus_term: str | None = None,
) -> dict[str, Any]:
    """Fetch exact module code, matching lines, glossary card, and anti-spoiler stage mode."""
    node = (
        await session.execute(
            select(RoadmapNode)
            .options(selectinload(RoadmapNode.learning_units))
            .where(RoadmapNode.slug == node_slug)
        )
    ).scalar_one_or_none()

    if node is None:
        return {
            "found": False,
            "node_slug": node_slug,
            "phase": 0,
            "evaluative_stage": unit_type in EVALUATIVE_STAGES,
            "code_excerpt": "",
            "matching_lines": [],
            "glossary_card": None,
        }

    worked_unit: LearningUnit | None = None
    active_unit: LearningUnit | None = None
    for unit in node.learning_units:
        if unit.unit_type == "worked_example":
            worked_unit = unit
        if unit.unit_type == unit_type:
            active_unit = unit

    glossary: list[dict[str, Any]] = []
    if active_unit and isinstance(active_unit.content_json, dict):
        stage_glossary = active_unit.content_json.get("concept_glossary")
        if isinstance(stage_glossary, list):
            glossary.extend(g for g in stage_glossary if isinstance(g, dict))
    if worked_unit and isinstance(worked_unit.content_json, dict):
        raw_glossary = worked_unit.content_json.get("concept_glossary")
        if isinstance(raw_glossary, list):
            seen_terms = {str(g.get("term")) for g in glossary}
            for g in raw_glossary:
                if isinstance(g, dict) and str(g.get("term")) not in seen_terms:
                    glossary.append(g)

    matched_card: dict[str, Any] | None = None
    if focus_term:
        ft_lower = focus_term.strip().lower()
        for g in glossary:
            if (
                str(g.get("term", "")).lower() == ft_lower
                or str(g.get("match", "")).lower() == ft_lower
            ):
                matched_card = g
                break

    # Extract only safe public code (never reveal hidden answers/solutions!)
    code_text = ""
    if active_unit and isinstance(active_unit.content_json, dict):
        if unit_type == "worked_example":
            code_text = str(active_unit.content_json.get("code") or "")
        elif unit_type == "faded_example":
            code_text = str(active_unit.content_json.get("starter_code") or "")
        elif unit_type == "debug_challenge":
            code_text = str(active_unit.content_json.get("buggy_code") or "")
    if not code_text and worked_unit and isinstance(worked_unit.content_json, dict):
        code_text = str(worked_unit.content_json.get("code") or "")

    needle = ""
    if matched_card:
        needle = str(matched_card.get("match") or matched_card.get("term") or "")
    elif focus_term:
        needle = focus_term

    matching_lines: list[str] = []
    if needle and code_text:
        needle_lower = needle.lower()
        for idx, line in enumerate(code_text.splitlines(), start=1):
            if needle_lower in line.lower():
                matching_lines.append(f"Linha {idx}: {line}")

    foundations: list[dict[str, Any]] = []
    if worked_unit and isinstance(worked_unit.content_json, dict):
        raw_foundations = worked_unit.content_json.get("foundations")
        if isinstance(raw_foundations, list):
            foundations = [f for f in raw_foundations if isinstance(f, dict)]

    return {
        "found": True,
        "node_slug": node.slug,
        "node_title": node.title,
        "phase": node.phase,
        "unit_type": unit_type,
        "evaluative_stage": unit_type in EVALUATIVE_STAGES,
        "code_excerpt": code_text,
        "matching_lines": matching_lines,
        "glossary_card": matched_card,
        "foundations": foundations,
    }


async def tool_get_allowed_vocabulary(
    session: AsyncSession,
    *,
    max_phase: int = 0,
    node_slug: str | None = None,
) -> dict[str, Any]:
    """
    Return concepts taught up to `node_slug` (via transitive prerequisite closure)
    or `max_phase` fallback so explanations never require untaught jargon.
    """
    all_nodes = list(
        (
            await session.execute(
                select(RoadmapNode)
                .options(selectinload(RoadmapNode.learning_units))
                .order_by(
                    RoadmapNode.phase.asc(),
                    RoadmapNode.position_y.asc(),
                    RoadmapNode.title.asc(),
                )
            )
        )
        .scalars()
        .all()
    )

    nodes_by_slug = {
        n.slug: {
            "slug": n.slug,
            "phase": n.phase,
            "prerequisites": list(n.prerequisites or []),
        }
        for n in all_nodes
    }

    if node_slug and node_slug in nodes_by_slug:
        allowed_slugs = get_allowed_node_slugs(nodes_by_slug, node_slug)
        effective_phase = int(nodes_by_slug[node_slug]["phase"])
        scoped_nodes = [n for n in all_nodes if n.slug in allowed_slugs]
    else:
        effective_phase = max_phase
        scoped_nodes = [n for n in all_nodes if n.phase <= max_phase]
        allowed_slugs = {n.slug for n in scoped_nodes}

    taught_modules: list[str] = []
    taught_terms: list[str] = []
    for n in scoped_nodes:
        taught_modules.append(f"Fase {n.phase}: {n.title}")
        for u in n.learning_units:
            if u.unit_type == "worked_example" and isinstance(u.content_json, dict):
                for g in u.content_json.get("concept_glossary") or []:
                    if isinstance(g, dict) and g.get("term"):
                        term_label = f"{g['term']} ({g.get('title', '')})"
                        if term_label not in taught_terms:
                            taught_terms.append(term_label)

    return {
        "max_phase": effective_phase,
        "node_slug": node_slug,
        "allowed_node_slugs": sorted(allowed_slugs),
        "pedagogical_rule": (
            "Explique usando APENAS conceitos já introduzidos nas subfases concluídas até aqui. "
            "PROIBIDO exigir sintaxe, bibliotecas ou protocolos de subfases futuras."
        ),
        "taught_modules": taught_modules,
        "taught_terms": taught_terms[:32],
    }


async def tool_search_official_docs(
    session: AsyncSession,
    *,
    query: str,
    focus_term: str | None = None,
    stack: str | None = None,
    max_phase: int | None = None,
    allowed_node_slugs: set[str] | list[str] | None = None,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Run hybrid pgvector search over official stack documentation within allowed curriculum scope."""
    slug_filter = set(allowed_node_slugs) if allowed_node_slugs is not None else None
    chunks = await hybrid_retrieve_docs(
        session,
        query=query,
        focus_term=focus_term,
        stack_filter=stack,
        max_phase=max_phase,
        allowed_node_slugs=slug_filter,
        top_k=top_k,
    )
    return [
        {
            "slug": c.slug,
            "stack": c.stack,
            "title": c.title,
            "source_name": c.source_name,
            "source_url": c.source_url,
            "content": c.content,
            "score": c.score,
            "retrieval_method": c.retrieval_method,
        }
        for c in chunks
    ]


@mcp.tool(
    name="get_active_study_context",
    description="Retorna o código atual da etapa, as linhas onde o símbolo aparece e o card didático do módulo.",
)
async def mcp_get_active_study_context(
    node_slug: str,
    unit_type: str = "worked_example",
    focus_term: str | None = None,
) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        return await tool_get_active_study_context(
            session,
            node_slug=node_slug,
            unit_type=unit_type,
            focus_term=focus_term,
        )


@mcp.tool(
    name="get_allowed_vocabulary",
    description="Lista os módulos e símbolos já ensinados nos pré-requisitos da subfase atual para evitar jargão futuro.",
)
async def mcp_get_allowed_vocabulary(
    max_phase: int = 0,
    node_slug: str | None = None,
) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        return await tool_get_allowed_vocabulary(
            session, max_phase=max_phase, node_slug=node_slug
        )


@mcp.tool(
    name="search_official_docs",
    description="Busca híbrida no pgvector na documentação oficial da stack respeitando o escopo da subfase.",
)
async def mcp_search_official_docs(
    query: str,
    focus_term: str | None = None,
    stack: str | None = None,
    max_phase: int | None = None,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    async with AsyncSessionLocal() as session:
        return await tool_search_official_docs(
            session,
            query=query,
            focus_term=focus_term,
            stack=stack,
            max_phase=max_phase,
            top_k=top_k,
        )


def tool_get_summary_gold_playbook(
    *,
    topic_query: str = "",
    stage: str | None = None,
    top_k: int = 2,
) -> dict[str, Any]:
    """Return Carbon Medium gold-standard rules and best-matching few-shot exemplars via RAG."""
    return {
        "playbook_rules": get_carbon_playbook_rules(),
        "matched_exemplars": retrieve_gold_exemplars(
            topic_query,
            stage=stage,
            top_k=max(1, min(6, top_k)),
        ),
    }


@mcp.tool(
    name="get_summary_gold_playbook",
    description=(
        "Retorna as diretrizes padrão-ouro (Carbon Medium) e busca via RAG os melhores exemplos few-shot "
        "para redação de resumos densos, questões comentadas sem spoiler e auditoria de gabaritos/lacunas."
    ),
)
async def mcp_get_summary_gold_playbook(
    topic_query: str = "",
    stage: str | None = None,
    top_k: int = 2,
) -> dict[str, Any]:
    return tool_get_summary_gold_playbook(
        topic_query=topic_query,
        stage=stage,
        top_k=top_k,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")

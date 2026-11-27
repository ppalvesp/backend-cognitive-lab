"""
Model Context Protocol (MCP) Server for Backend Cognitive Lab.

Exposes structured tools so local models (e.g. Qwen3 8B via Ollama) and external
MCP clients can inspect the learner's active code stage, allowed phase vocabulary,
and official stack documentation indexed in PostgreSQL + pgvector without hallucinating.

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
from app.services.rag_retriever import hybrid_retrieve_docs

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
    if worked_unit and isinstance(worked_unit.content_json, dict):
        raw_glossary = worked_unit.content_json.get("concept_glossary")
        if isinstance(raw_glossary, list):
            glossary = [g for g in raw_glossary if isinstance(g, dict)]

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
    }


async def tool_get_allowed_vocabulary(
    session: AsyncSession,
    *,
    max_phase: int,
) -> dict[str, Any]:
    """Return concepts taught up to max_phase so explanations never require untaught jargon."""
    nodes = list(
        (
            await session.execute(
                select(RoadmapNode)
                .options(selectinload(RoadmapNode.learning_units))
                .where(RoadmapNode.phase <= max_phase)
                .order_by(RoadmapNode.phase.asc(), RoadmapNode.title.asc())
            )
        )
        .scalars()
        .all()
    )

    taught_modules: list[str] = []
    taught_terms: list[str] = []
    for n in nodes:
        taught_modules.append(f"Fase {n.phase}: {n.title}")
        for u in n.learning_units:
            if u.unit_type == "worked_example" and isinstance(u.content_json, dict):
                for g in u.content_json.get("concept_glossary") or []:
                    if isinstance(g, dict) and g.get("term"):
                        term_label = f"{g['term']} ({g.get('title', '')})"
                        if term_label not in taught_terms:
                            taught_terms.append(term_label)

    return {
        "max_phase": max_phase,
        "pedagogical_rule": (
            "Explique usando apenas conceitos já introduzidos até esta fase. "
            "Se precisar mencionar algo novo, defina-o antes em linguagem simples."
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
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Run hybrid pgvector search over official stack documentation."""
    chunks = await hybrid_retrieve_docs(
        session,
        query=query,
        focus_term=focus_term,
        stack_filter=stack,
        max_phase=max_phase,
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
    description="Lista os módulos e símbolos já ensinados até a fase atual para evitar jargão ainda não visto.",
)
async def mcp_get_allowed_vocabulary(max_phase: int = 0) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        return await tool_get_allowed_vocabulary(session, max_phase=max_phase)


@mcp.tool(
    name="search_official_docs",
    description="Busca híbrida no pgvector na documentação oficial da stack (Python 3.12, FastAPI, HTTP/RFC, DNS).",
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


if __name__ == "__main__":
    mcp.run(transport="stdio")

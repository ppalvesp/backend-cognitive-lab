from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import get_optional_current_user
from app.models.user import User
from app.schemas.tutor import (
    TutorChatRequest,
    TutorChatResponse,
    TutorRuntimeStatusResponse,
)
from app.services.rag_retriever import ensure_official_docs_seeded
from app.services.rag_tutor import (
    TutorUnavailableError,
    answer_tutor_question,
    inspect_tutor_runtime_status,
)

router = APIRouter(prefix="/tutor", tags=["tutor"])


@router.get(
    "/status",
    response_model=TutorRuntimeStatusResponse,
    summary="Check local Ollama (Qwen3 + bge-m3), pgvector RAG index count, and MCP tools",
)
async def get_tutor_status(
    session: AsyncSession = Depends(get_db_session),
) -> TutorRuntimeStatusResponse:
    return await inspect_tutor_runtime_status(session)


@router.post(
    "/chat",
    response_model=TutorChatResponse,
    summary="Ask an open-ended or suggested question grounded in MCP study context and pgvector RAG",
)
async def chat_with_concept_tutor(
    payload: TutorChatRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> TutorChatResponse:
    level = current_user.experience_level if current_user else "zero"
    try:
        return await answer_tutor_question(
            session,
            payload=payload,
            experience_level=level,
        )
    except TutorUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.post(
    "/reindex",
    summary="Re-embed official documentation chunks in pgvector (uses Ollama bge-m3 when online)",
)
async def reindex_official_docs(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    count = await ensure_official_docs_seeded(session, force_reembed=True)
    status_info = await inspect_tutor_runtime_status(session)
    return {
        "reindexed_chunks": count,
        "ollama_reachable": status_info.ollama_reachable,
        "configured_embed_model": status_info.configured_embed_model,
    }

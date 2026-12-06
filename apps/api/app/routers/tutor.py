from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_optional_current_user
from app.models.roadmap import RoadmapNode
from app.models.user import User
from app.schemas.tutor import (
    TutorChatRequest,
    TutorChatResponse,
    TutorRuntimeStatusResponse,
)
from app.services.doubt_tracker import (
    format_exercise_label,
    upsert_learner_doubt,
)
from app.services.rag_retriever import ensure_official_docs_seeded
from app.services.rag_tutor import (
    TutorUnavailableError,
    answer_tutor_question,
    inspect_tutor_runtime_status,
    prepare_tutor_sse_stream,
)

router = APIRouter(prefix="/tutor", tags=["tutor"])


async def _record_tutor_doubt_if_authenticated(
    session: AsyncSession,
    current_user: User | None,
    payload: TutorChatRequest,
) -> None:
    if current_user is None or payload.unit_type == "doubts_review":
        return
    node = (
        await session.execute(
            select(RoadmapNode)
            .options(selectinload(RoadmapNode.learning_units))
            .where(RoadmapNode.slug == payload.node_slug.strip())
        )
    ).scalar_one_or_none()
    if node is None:
        return
    matched_unit = next(
        (u for u in node.learning_units if u.unit_type == payload.unit_type),
        None,
    )
    focus = (payload.focus_term or "").strip()
    concept_label = (
        f"Dúvida sobre `{focus}`"
        if focus
        else payload.question.strip()[:95]
    )
    await upsert_learner_doubt(
        session,
        user_id=current_user.id,
        node=node,
        unit=matched_unit,
        phase=node.phase,
        node_slug=node.slug,
        node_title=node.title,
        unit_type=matched_unit.unit_type if matched_unit else payload.unit_type,
        exercise_label=format_exercise_label(
            matched_unit.unit_type if matched_unit else payload.unit_type,
            matched_unit.content_json if matched_unit else None,
        ),
        source="tutor_question",
        concept_key=focus or payload.question.strip()[:70],
        concept_label=concept_label,
        detail=f"Pergunta enviada ao Tutor IA durante o estudo de {node.title}.",
        user_excerpt=payload.question.strip(),
    )
    await session.commit()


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
        response = await answer_tutor_question(
            session,
            payload=payload,
            experience_level=level,
        )
    except TutorUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    await _record_tutor_doubt_if_authenticated(session, current_user, payload)
    return response


@router.post(
    "/chat/stream",
    summary="Stream Tutor IA tokens incrementally via Server-Sent Events (SSE)",
)
async def stream_chat_with_concept_tutor(
    payload: TutorChatRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> StreamingResponse:
    level = current_user.experience_level if current_user else "zero"
    try:
        event_stream = await prepare_tutor_sse_stream(
            session,
            payload=payload,
            experience_level=level,
        )
    except TutorUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    await _record_tutor_doubt_if_authenticated(session, current_user, payload)
    return StreamingResponse(
        event_stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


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

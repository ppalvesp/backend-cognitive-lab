import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import case, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user
from app.models.progress import LearnerDoubt
from app.models.roadmap import RoadmapNode
from app.models.user import User
from app.schemas.doubts import (
    CreateManualDoubtRequest,
    DoubtListResponse,
    LearnerDoubtRead,
    PhaseDoubtSummary,
    UpdateLearnerDoubtRequest,
    WeakestSubphaseSummary,
)
from app.services.doubt_tracker import (
    PHASE_TITLES,
    backfill_doubts_from_attempt_logs,
    format_exercise_label,
    format_phase_title,
    upsert_learner_doubt,
)

router = APIRouter(prefix="/doubts", tags=["doubts"])


@router.get(
    "",
    response_model=DoubtListResponse,
    summary="List all learner doubts and weaknesses grouped with priority insights",
)
async def list_learner_doubts(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> DoubtListResponse:
    await backfill_doubts_from_attempt_logs(session, current_user.id)

    status_rank = case((LearnerDoubt.status == "open", 0), else_=1)
    rows = list(
        (
            await session.execute(
                select(LearnerDoubt)
                .where(LearnerDoubt.user_id == current_user.id)
                .order_by(
                    status_rank.asc(),
                    desc(LearnerDoubt.occurrences),
                    desc(LearnerDoubt.last_seen_at),
                )
            )
        )
        .scalars()
        .all()
    )

    items = [LearnerDoubtRead.model_validate(r) for r in rows]
    open_items = [it for it in items if it.status == "open"]
    resolved_items = [it for it in items if it.status == "resolved"]
    recurrent_count = sum(1 for it in open_items if it.occurrences >= 2)

    by_phase: list[PhaseDoubtSummary] = []
    for p_num in sorted(PHASE_TITLES.keys()):
        p_open = sum(1 for it in open_items if it.phase == p_num)
        p_res = sum(1 for it in resolved_items if it.phase == p_num)
        if p_open > 0 or p_res > 0:
            by_phase.append(
                PhaseDoubtSummary(
                    phase=p_num,
                    phase_title=format_phase_title(p_num),
                    open_count=p_open,
                    resolved_count=p_res,
                )
            )

    subphase_agg: dict[str, dict[str, object]] = {}
    for it in open_items:
        bucket = subphase_agg.get(it.node_slug)
        if bucket is None:
            subphase_agg[it.node_slug] = {
                "node_slug": it.node_slug,
                "node_title": it.node_title,
                "phase": it.phase,
                "phase_title": it.phase_title,
                "open_count": 1,
                "total_occurrences": it.occurrences,
            }
        else:
            bucket["open_count"] = int(bucket["open_count"]) + 1  # type: ignore[arg-type]
            bucket["total_occurrences"] = (
                int(bucket["total_occurrences"]) + it.occurrences  # type: ignore[arg-type]
            )

    weakest_subphase: WeakestSubphaseSummary | None = None
    if subphase_agg:
        top_bucket = max(
            subphase_agg.values(),
            key=lambda b: (int(b["total_occurrences"]), int(b["open_count"])),  # type: ignore[arg-type]
        )
        weakest_subphase = WeakestSubphaseSummary.model_validate(top_bucket)

    top_weaknesses = open_items[:5]

    return DoubtListResponse(
        total_open=len(open_items),
        total_resolved=len(resolved_items),
        recurrent_count=recurrent_count,
        weakest_subphase=weakest_subphase,
        by_phase=by_phase,
        top_weaknesses=top_weaknesses,
        items=items,
    )


@router.post(
    "",
    response_model=LearnerDoubtRead,
    status_code=status.HTTP_201_CREATED,
    summary="Manually record a study doubt linked to a phase, subphase, and exercise",
)
async def create_manual_doubt(
    payload: CreateManualDoubtRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> LearnerDoubtRead:
    node = (
        await session.execute(
            select(RoadmapNode)
            .options(selectinload(RoadmapNode.learning_units))
            .where(RoadmapNode.slug == payload.node_slug.strip())
        )
    ).scalar_one_or_none()
    if node is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Subfase '{payload.node_slug}' não encontrada.",
        )

    matched_unit = next(
        (u for u in node.learning_units if u.unit_type == payload.unit_type),
        None,
    )
    doubt = await upsert_learner_doubt(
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
        source="manual",
        concept_key=f"manual-{payload.concept_label}",
        concept_label=payload.concept_label.strip(),
        detail=payload.detail.strip(),
    )
    if payload.personal_note is not None:
        doubt.personal_note = payload.personal_note.strip() or None

    await session.commit()
    await session.refresh(doubt)
    return LearnerDoubtRead.model_validate(doubt)


@router.patch(
    "/{doubt_id}",
    response_model=LearnerDoubtRead,
    summary="Mark a doubt as open/resolved or save personal notes for a teacher/mentor",
)
async def update_learner_doubt(
    doubt_id: uuid.UUID,
    payload: UpdateLearnerDoubtRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> LearnerDoubtRead:
    doubt = (
        await session.execute(
            select(LearnerDoubt).where(
                LearnerDoubt.id == doubt_id,
                LearnerDoubt.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if doubt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dúvida não encontrada.",
        )

    if payload.status is not None:
        doubt.status = payload.status
        doubt.resolved_at = (
            datetime.now(UTC) if payload.status == "resolved" else None
        )

    if "personal_note" in payload.model_fields_set:
        note = (payload.personal_note or "").strip()
        doubt.personal_note = note if note else None

    await session.commit()
    await session.refresh(doubt)
    return LearnerDoubtRead.model_validate(doubt)


@router.delete(
    "/{doubt_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a recorded learner doubt",
)
async def delete_learner_doubt(
    doubt_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    doubt = (
        await session.execute(
            select(LearnerDoubt).where(
                LearnerDoubt.id == doubt_id,
                LearnerDoubt.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if doubt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dúvida não encontrada.",
        )

    await session.delete(doubt)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

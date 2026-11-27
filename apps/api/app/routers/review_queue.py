from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user
from app.models.progress import AttemptLog, UserCardState
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.science import ScienceRef
from app.models.user import User
from app.schemas.review import (
    CalibrationFeedbackSchema,
    ReviewGradeRequest,
    ReviewGradeResponse,
    ReviewQueueItem,
    ReviewQueueResponse,
)
from app.schemas.science import ScienceRefRead
from app.services.fsrs_engine import (
    FSRSCardInput,
    FSRSEngine,
    default_fsrs_engine,
)
from app.services.interleaving import (
    InterleaveCandidate,
    compute_review_urgency,
    has_no_adjacent_duplicate_nodes,
    interleave_candidates,
)

router = APIRouter(prefix="/review", tags=["review"])

REVIEWABLE_UNIT_TYPES: tuple[str, ...] = (
    "pretest",
    "faded_example",
    "blind_summary",
    "debug_challenge",
)


@router.get(
    "/queue",
    response_model=ReviewQueueResponse,
    summary="Build an interleaved FSRS daily review queue mixing distinct roadmap nodes",
)
async def get_interleaved_review_queue(
    limit: int = Query(default=20, ge=1, le=50),
    include_new: bool = Query(
        default=False,
        description="Supplement due reviews with new unstudied active units across distinct nodes.",
    ),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ReviewQueueResponse:
    now = datetime.now(UTC)

    refs_result = await session.execute(select(ScienceRef))
    refs_by_tag = {
        ref.principle_tag: ScienceRefRead.model_validate(ref)
        for ref in refs_result.scalars().all()
    }

    # Fetch all due cards for the current learner joined with unit + node
    due_stmt = (
        select(UserCardState)
        .options(
            selectinload(UserCardState.unit).selectinload(LearningUnit.node)
        )
        .where(
            UserCardState.user_id == current_user.id,
            UserCardState.due_date <= now,
        )
    )
    due_cards = list((await session.execute(due_stmt)).scalars().all())

    # Inspect latest attempt per due unit to detect unresolved illusion_of_competence
    due_unit_ids = [c.unit_id for c in due_cards]
    latest_attempt_by_unit: dict[object, AttemptLog] = {}
    if due_unit_ids:
        attempts_stmt = (
            select(AttemptLog)
            .where(
                AttemptLog.user_id == current_user.id,
                AttemptLog.unit_id.in_(due_unit_ids),
            )
            .order_by(desc(AttemptLog.created_at))
        )
        for attempt in (await session.execute(attempts_stmt)).scalars().all():
            if attempt.unit_id not in latest_attempt_by_unit:
                latest_attempt_by_unit[attempt.unit_id] = attempt

    candidates: list[InterleaveCandidate[ReviewQueueItem]] = []
    illusion_alerts_count = 0

    for card in due_cards:
        unit = card.unit
        node = unit.node
        last_dt = card.last_reviewed_at or card.due_date
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=UTC)
        elapsed_days = max(0.0, (now - last_dt).total_seconds() / 86400.0)
        retrievability = FSRSEngine.compute_retrievability(
            card.stability, elapsed_days
        )

        last_attempt = latest_attempt_by_unit.get(unit.id)
        has_illusion = bool(
            last_attempt is not None
            and not last_attempt.is_correct
            and last_attempt.confidence_level == "high"
        )
        if has_illusion:
            illusion_alerts_count += 1

        urgency = compute_review_urgency(
            retrievability=retrievability,
            difficulty=card.difficulty,
            due_date=card.due_date,
            now=now,
            has_illusion_alert=has_illusion,
        )
        principle_tag = str(unit.rubric_json.get("principle_tag", ""))
        queue_item = ReviewQueueItem(
            card_state_id=card.id,
            unit_id=unit.id,
            node_id=node.id,
            node_slug=node.slug,
            node_title=node.title,
            phase=node.phase,
            unit_type=unit.unit_type,  # type: ignore[arg-type]
            content_json=unit.content_json,
            rubric_json=unit.rubric_json,
            state=card.state,  # type: ignore[arg-type]
            stability=card.stability,
            difficulty=card.difficulty,
            retrievability=retrievability,
            due_date=card.due_date,
            lapses=card.lapses,
            priority_reason=(
                "illusion_of_competence" if has_illusion else "overdue"
            ),
            urgency_score=urgency,
            unit_science_tip=refs_by_tag.get(principle_tag),
        )
        candidates.append(
            InterleaveCandidate(
                item_id=str(unit.id),
                node_slug=node.slug,
                urgency_score=urgency,
                has_illusion_alert=has_illusion,
                payload=queue_item,
            )
        )

    # Optional warm-up supplementation with unstudied cards across distinct nodes
    if include_new and len(candidates) < limit:
        existing_cards_stmt = select(UserCardState.unit_id).where(
            UserCardState.user_id == current_user.id
        )
        studied_unit_ids = set(
            (await session.execute(existing_cards_stmt)).scalars().all()
        )
        new_units_stmt = (
            select(LearningUnit)
            .join(RoadmapNode, RoadmapNode.id == LearningUnit.node_id)
            .options(selectinload(LearningUnit.node))
            .where(LearningUnit.unit_type.in_(REVIEWABLE_UNIT_TYPES))
            .order_by(RoadmapNode.phase.asc(), LearningUnit.order_index.asc())
        )
        for unit in (await session.execute(new_units_stmt)).scalars().all():
            if unit.id in studied_unit_ids:
                continue
            node = unit.node
            principle_tag = str(unit.rubric_json.get("principle_tag", ""))
            urgency = round(10.0 - unit.order_index, 4)
            queue_item = ReviewQueueItem(
                card_state_id=None,
                unit_id=unit.id,
                node_id=node.id,
                node_slug=node.slug,
                node_title=node.title,
                phase=node.phase,
                unit_type=unit.unit_type,  # type: ignore[arg-type]
                content_json=unit.content_json,
                rubric_json=unit.rubric_json,
                state="new",
                stability=0.0,
                difficulty=0.0,
                retrievability=0.0,
                due_date=now,
                lapses=0,
                priority_reason="new",
                urgency_score=urgency,
                unit_science_tip=refs_by_tag.get(principle_tag),
            )
            candidates.append(
                InterleaveCandidate(
                    item_id=str(unit.id),
                    node_slug=node.slug,
                    urgency_score=urgency,
                    has_illusion_alert=False,
                    payload=queue_item,
                )
            )

    interleaved = interleave_candidates(candidates, limit=limit)
    items = [entry.payload for entry in interleaved]
    distinct_nodes = {item.node_slug for item in items}
    is_interleaved = (
        len(items) <= 1
        or (
            len(distinct_nodes) >= 2
            and has_no_adjacent_duplicate_nodes([i.node_slug for i in items])
        )
    )

    return ReviewQueueResponse(
        generated_at=now,
        total_due=len(due_cards),
        returned_count=len(items),
        distinct_nodes_count=len(distinct_nodes),
        is_interleaved=is_interleaved,
        illusion_alerts_count=illusion_alerts_count,
        science_tip=refs_by_tag.get("interleaving"),
        items=items,
    )


async def _process_review_grade(
    payload: ReviewGradeRequest,
    session: AsyncSession,
    current_user: User,
) -> ReviewGradeResponse:
    unit_result = await session.execute(
        select(LearningUnit)
        .options(selectinload(LearningUnit.node))
        .where(LearningUnit.id == payload.unit_id)
    )
    unit = unit_result.scalar_one_or_none()
    if unit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Learning unit '{payload.unit_id}' not found.",
        )

    card_result = await session.execute(
        select(UserCardState).where(
            UserCardState.user_id == current_user.id,
            UserCardState.unit_id == unit.id,
        )
    )
    card_state = card_result.scalar_one_or_none()

    card_input = (
        FSRSCardInput(
            stability=card_state.stability,
            difficulty=card_state.difficulty,
            lapses=card_state.lapses,
            state=card_state.state,  # type: ignore[arg-type]
            due_date=card_state.due_date,
            last_reviewed_at=card_state.last_reviewed_at,
        )
        if card_state is not None
        else FSRSCardInput()
    )

    now = datetime.now(UTC)
    schedule = default_fsrs_engine.schedule_review(
        card=card_input,
        rating=payload.rating,
        confidence_level=payload.confidence_level,
        now=now,
    )

    if card_state is None:
        card_state = UserCardState(
            user_id=current_user.id,
            unit_id=unit.id,
            stability=schedule.stability,
            difficulty=schedule.difficulty,
            due_date=schedule.due_date,
            lapses=schedule.lapses,
            state=schedule.state,
            last_reviewed_at=schedule.last_reviewed_at,
        )
        session.add(card_state)
    else:
        card_state.stability = schedule.stability
        card_state.difficulty = schedule.difficulty
        card_state.due_date = schedule.due_date
        card_state.lapses = schedule.lapses
        card_state.state = schedule.state
        card_state.last_reviewed_at = schedule.last_reviewed_at

    score_by_rating = {1: 0.0, 2: 0.65, 3: 0.85, 4: 1.0}
    attempt = AttemptLog(
        user_id=current_user.id,
        unit_id=unit.id,
        user_answer={
            **payload.user_answer,
            "fsrs_rating": payload.rating,
        },
        confidence_level=payload.confidence_level,
        is_correct=schedule.calibration.is_correct,
        score=score_by_rating[payload.rating],
        ai_feedback={
            "calibration_status": schedule.calibration.status,
            "illusion_of_competence": schedule.calibration.illusion_of_competence,
            "message": schedule.calibration.message,
            "interval_days": schedule.interval_days,
        },
        device_type=payload.device_type,
    )
    session.add(attempt)
    await session.commit()
    await session.refresh(card_state)
    await session.refresh(attempt)

    cal_ref_result = await session.execute(
        select(ScienceRef).where(
            ScienceRef.principle_tag == "metacognitive_calibration"
        )
    )
    cal_ref = cal_ref_result.scalar_one_or_none()

    return ReviewGradeResponse(
        attempt_id=attempt.id,
        card_state_id=card_state.id,
        unit_id=unit.id,
        node_slug=unit.node.slug,
        rating=payload.rating,
        state=schedule.state,
        stability=schedule.stability,
        difficulty=schedule.difficulty,
        retrievability_before=schedule.retrievability_before,
        interval_days=schedule.interval_days,
        due_date=schedule.due_date,
        lapses=schedule.lapses,
        last_reviewed_at=schedule.last_reviewed_at,
        calibration=CalibrationFeedbackSchema(
            status=schedule.calibration.status,
            illusion_of_competence=schedule.calibration.illusion_of_competence,
            priority_boosted=schedule.calibration.priority_boosted,
            confidence_level=schedule.calibration.confidence_level,
            is_correct=schedule.calibration.is_correct,
            message=schedule.calibration.message,
            science_tip=(
                ScienceRefRead.model_validate(cal_ref)
                if cal_ref is not None
                else None
            ),
        ),
    )


@router.post(
    "/grade",
    response_model=ReviewGradeResponse,
    summary="Submit a spaced-repetition recall rating (1..4) with metacognitive confidence",
)
async def submit_review_grade(
    payload: ReviewGradeRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ReviewGradeResponse:
    return await _process_review_grade(payload, session, current_user)


@router.post(
    "/queue",
    response_model=ReviewGradeResponse,
    include_in_schema=False,
)
async def submit_review_grade_queue_alias(
    payload: ReviewGradeRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ReviewGradeResponse:
    return await _process_review_grade(payload, session, current_user)

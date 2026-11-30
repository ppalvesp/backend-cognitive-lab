from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user
from app.mcp_server import (
    tool_get_active_study_context,
    tool_get_allowed_vocabulary,
    tool_search_official_docs,
)
from app.models.progress import AttemptLog, UserCardState
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.science import ScienceRef
from app.models.user import User
from app.schemas.review import (
    CalibrationFeedbackSchema,
    ReviewEvaluateAnswerRequest,
    ReviewEvaluateAnswerResponse,
    ReviewGradeRequest,
    ReviewGradeResponse,
    ReviewQueueItem,
    ReviewQueueResponse,
)
from app.schemas.science import ScienceRefRead
from app.services.ai_grader import OllamaUnavailableError, grade_blind_summary
from app.services.doubt_tracker import (
    record_doubt_from_review_grade,
    record_doubts_from_summary_payload,
)
from app.services.fsrs_engine import (
    FSRSCardInput,
    FSRSEngine,
    default_fsrs_engine,
    score_to_fsrs_rating,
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
    *,
    record_review_doubt: bool = True,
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
    if record_review_doubt:
        await record_doubt_from_review_grade(
            session,
            user_id=current_user.id,
            unit=unit,
            rating=payload.rating,
            illusion_of_competence=schedule.calibration.illusion_of_competence,
            calibration_message=schedule.calibration.message,
            user_answer=payload.user_answer,
            seen_at=now,
        )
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


def _extract_review_prompt_and_rubric(
    unit: LearningUnit,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build an AI-gradable prompt & rubric for any reviewable unit type."""
    content = dict(unit.content_json or {})
    rubric = dict(unit.rubric_json or {})

    if unit.unit_type == "blind_summary":
        return content, rubric

    if unit.unit_type == "pretest":
        questions = content.get("questions") or []
        q0 = questions[0] if isinstance(questions, list) and questions else {}
        prompt_text = str(q0.get("prompt") or content.get("title") or "")
        correct_id = str(q0.get("correct_option_id") or "")
        options = q0.get("options") or []
        correct_opt_text = ""
        for opt in options:
            if isinstance(opt, dict) and str(opt.get("id")) == correct_id:
                correct_opt_text = str(opt.get("text") or "")
                break
        explanation = str(q0.get("explanation") or "")
        keywords = [
            w
            for w in f"{correct_opt_text} {explanation}".lower().split()
            if len(w) >= 4
        ][:12]
        return (
            {
                "elaborative_prompt": prompt_text,
                "min_words": 12,
            },
            {
                "minimum_passing_score": 0.70,
                "required_concepts": [
                    {
                        "concept_id": f"pretest_{unit.node.slug}",
                        "label": f"Mecanismo central de {unit.node.title}",
                        "description": f"{correct_opt_text} — {explanation}".strip(" —"),
                        "keywords": keywords,
                        "weight": 1.0,
                    }
                ],
            },
        )

    if unit.unit_type == "debug_challenge":
        incident = str(content.get("incident_context") or "")
        logs = str(content.get("symptom_logs") or "")
        fix_exp = str(content.get("fix_explanation") or "")
        keywords = [w for w in fix_exp.lower().split() if len(w) >= 4][:12]
        return (
            {
                "elaborative_prompt": (
                    f"Diagnóstico de incidente: {incident}\n"
                    f"Sintoma: {logs}\n"
                    "Explique com suas palavras qual é a causa raiz do bug e como corrigi-lo."
                ),
                "min_words": 12,
            },
            {
                "minimum_passing_score": 0.70,
                "required_concepts": [
                    {
                        "concept_id": f"debug_{unit.node.slug}",
                        "label": f"Causa raiz e correção em {unit.node.title}",
                        "description": fix_exp,
                        "keywords": keywords,
                        "weight": 1.0,
                    }
                ],
            },
        )

    # faded_example
    instructions = str(
        content.get("instructions")
        or "Explique o que falta neste código e por que cada parte é necessária."
    )
    blanks = content.get("blanks") or []
    required_concepts: list[dict[str, Any]] = []
    for idx, blank in enumerate(blanks):
        if not isinstance(blank, dict):
            continue
        expected = str(blank.get("expected") or "")
        hint = str(blank.get("hint") or "")
        required_concepts.append(
            {
                "concept_id": str(blank.get("id") or f"blank_{idx}"),
                "label": f"Elemento: {expected or f'lacuna {idx + 1}'}",
                "description": hint or f"Explicar o uso de '{expected}' no código.",
                "keywords": [
                    k
                    for k in [expected.lower(), *(hint.lower().split())]
                    if len(k) >= 3
                ][:8],
                "weight": 1.0,
            }
        )
    return (
        {
            "elaborative_prompt": instructions,
            "min_words": 12,
        },
        {
            "minimum_passing_score": 0.70,
            "required_concepts": required_concepts,
        },
    )


@router.post(
    "/evaluate-answer",
    response_model=ReviewEvaluateAnswerResponse,
    summary="Evaluate a discursive review answer via local Ollama + RAG + MCP and auto-schedule FSRS",
)
async def evaluate_discursive_review_answer(
    payload: ReviewEvaluateAnswerRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ReviewEvaluateAnswerResponse:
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

    # Ground discursive review grading in all 3 MCP tools + local vector RAG
    await tool_get_active_study_context(
        session,
        node_slug=unit.node.slug,
        unit_type=unit.unit_type,
    )
    vocab_ctx = await tool_get_allowed_vocabulary(
        session, max_phase=unit.node.phase
    )
    rag_docs = await tool_search_official_docs(
        session,
        query=f"{unit.node.title} {payload.user_answer_text}",
        max_phase=unit.node.phase,
        top_k=3,
    )
    mcp_tools_used = [
        "get_active_study_context",
        "get_allowed_vocabulary",
        "search_official_docs",
    ]

    content_for_grader, rubric_for_grader = _extract_review_prompt_and_rubric(
        unit
    )

    try:
        evaluation = await grade_blind_summary(
            summary_text=payload.user_answer_text,
            node_title=unit.node.title,
            content_json=content_for_grader,
            rubric_json=rubric_for_grader,
            experience_level=current_user.experience_level,
            rag_docs=rag_docs,
            vocab_ctx=vocab_ctx,
            mcp_tools_used=mcp_tools_used,
        )
    except OllamaUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    auto_rating = score_to_fsrs_rating(evaluation.passed, evaluation.score)
    await record_doubts_from_summary_payload(
        session,
        user_id=current_user.id,
        unit=unit,
        summary_text=payload.user_answer_text,
        feedback=evaluation.model_dump(),
        is_review=True,
    )
    grade_result = await _process_review_grade(
        payload=ReviewGradeRequest(
            unit_id=unit.id,
            rating=auto_rating,
            confidence_level=payload.confidence_level,
            user_answer={
                "discursive_answer": payload.user_answer_text,
                "ai_score": evaluation.score,
                "grader_mode": evaluation.grader_mode,
            },
            device_type=payload.device_type,
        ),
        session=session,
        current_user=current_user,
        record_review_doubt=False,
    )

    return ReviewEvaluateAnswerResponse(
        unit_id=unit.id,
        node_slug=unit.node.slug,
        score=evaluation.score,
        passed=evaluation.passed,
        grader_mode=evaluation.grader_mode,
        model_used=evaluation.model_used,
        tutor_tone=evaluation.tutor_tone,
        concept_breakdown=evaluation.concept_breakdown,
        conceptual_gaps=evaluation.conceptual_gaps,
        detected_misconceptions=evaluation.detected_misconceptions,
        elaborative_follow_up=evaluation.elaborative_follow_up,
        mcp_tools_used=evaluation.mcp_tools_used,
        rag_citations=evaluation.rag_citations,
        grade=grade_result,
    )

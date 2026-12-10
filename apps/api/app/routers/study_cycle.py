import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user, get_optional_current_user
from app.mcp_server import (
    tool_get_active_study_context,
    tool_get_allowed_vocabulary,
    tool_search_official_docs,
)
from app.models.progress import AttemptLog, UserCardState
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.science import ScienceRef
from app.models.user import User
from app.schemas.science import ScienceRefRead
from app.schemas.study import (
    AttemptSubmissionRequest,
    AttemptSubmissionResponse,
    EvaluateSummaryRequest,
    EvaluateSummaryResponse,
    LearningUnitRead,
    NodeStudyCycleResponse,
    PretestAnchorRequest,
    PretestAnchorResponse,
    PretestGenerateRequest,
    PretestGenerateResponse,
    RunPythonSandboxRequest,
    RunPythonSandboxResponse,
    RunSqlSandboxRequest,
    RunSqlSandboxResponse,
)
from app.services.ai_grader import (
    OllamaUnavailableError,
    generate_conceptual_anchor,
    grade_blind_summary,
    grade_with_deterministic_rubric,
)
from app.services.doubt_tracker import (
    format_exercise_label,
    record_doubts_from_summary_payload,
    record_doubts_from_unit_attempt,
    upsert_learner_doubt,
)
from app.services.fsrs_engine import (
    FSRSCardInput,
    default_fsrs_engine,
    score_to_fsrs_rating,
)
from app.services.pretest_generator import (
    generate_dynamic_pretest_variant,
    verify_pretest_variant_token,
)
from app.services.python_sandbox import run_python_in_sandbox
from app.services.sql_sandbox import run_sql_in_sandbox
from app.services.study_notebook import export_learner_study_notebook

router = APIRouter(prefix="/study", tags=["study"])


def _resolve_faded_expected_code(content: dict[str, Any]) -> str | None:
    solution = str(content.get("solution_code") or "").strip()
    if solution:
        return solution
    starter = str(content.get("starter_code") or "")
    blanks: list[dict[str, Any]] = content.get("blanks", [])
    if not starter or not blanks:
        return None
    output = starter
    for blank in blanks:
        placeholder = str(blank.get("placeholder") or "")
        accepted = blank.get("expected_answers") or []
        if not placeholder or not accepted:
            return None
        output = output.replace(placeholder, str(accepted[0]).strip(), 1)
    return output


def _synthesize_faded_learner_code(
    content: dict[str, Any],
    submitted_blanks: dict[str, Any],
) -> str | None:
    starter = str(content.get("starter_code") or "")
    blanks: list[dict[str, Any]] = content.get("blanks", [])
    if not starter or not blanks:
        return None
    output = starter
    for blank in blanks:
        bid = str(blank.get("id") or "")
        placeholder = str(blank.get("placeholder") or "")
        val = str(submitted_blanks.get(bid, "")).strip()
        if not placeholder or not val:
            return None
        output = output.replace(placeholder, val, 1)
    return output


def _evaluate_unit_attempt(
    unit: LearningUnit,
    user_answer: dict[str, Any],
    experience_level: str = "beginner",
) -> tuple[bool, float, dict[str, Any]]:
    """Deterministically evaluate structured study attempts."""
    content = unit.content_json
    rubric = unit.rubric_json

    if unit.unit_type == "pretest":
        submitted_answers: dict[str, str] = user_answer.get("answers", {})
        variant_token = user_answer.get("variant_token")
        dynamic_key = (
            verify_pretest_variant_token(
                token=str(variant_token),
                expected_unit_id=str(unit.id),
            )
            if isinstance(variant_token, str) and variant_token
            else None
        )

        if dynamic_key:
            correct_count = 0
            per_question: list[dict[str, Any]] = []
            for qid, meta in dynamic_key.items():
                chosen = submitted_answers.get(qid)
                expected = meta["correct_option_id"]
                hit = chosen == expected
                if hit:
                    correct_count += 1
                per_question.append(
                    {
                        "question_id": qid,
                        "prompt": meta.get("prompt", ""),
                        "selected_option_id": chosen,
                        "correct_option_id": expected,
                        "is_correct": hit,
                        "explanation": meta.get("explanation", ""),
                    }
                )
            score = round(correct_count / max(1, len(dynamic_key)), 4)
            return (
                score >= 0.66,
                score,
                {
                    "correct_count": correct_count,
                    "total_questions": len(dynamic_key),
                    "theory_unlocked": True,
                    "questions": per_question,
                },
            )

        questions: list[dict[str, Any]] = content.get("questions", [])
        if not questions:
            return True, 1.0, {"detail": "Pretest completed."}

        correct_count = 0
        per_question = []
        for question in questions:
            qid = question["id"]
            chosen = submitted_answers.get(qid)
            expected = question["correct_option_id"]
            hit = chosen == expected
            if hit:
                correct_count += 1
            per_question.append(
                {
                    "question_id": qid,
                    "selected_option_id": chosen,
                    "correct_option_id": expected,
                    "is_correct": hit,
                    "explanation": question.get("explanation", ""),
                }
            )
        score = round(correct_count / len(questions), 4)
        return (
            score >= 0.66,
            score,
            {
                "correct_count": correct_count,
                "total_questions": len(questions),
                "theory_unlocked": True,
                "questions": per_question,
            },
        )

    if unit.unit_type == "worked_example":
        return (
            True,
            1.0,
            {"detail": "Worked example studied and acknowledged."},
        )

    if unit.unit_type == "faded_example":
        blanks: list[dict[str, Any]] = content.get("blanks", [])
        submitted_blanks: dict[str, str] = user_answer.get("blanks", {})
        if not blanks:
            return True, 1.0, {"detail": "No blanks configured."}

        hits = 0
        results: list[dict[str, Any]] = []
        for blank in blanks:
            bid = blank["id"]
            raw_val = str(submitted_blanks.get(bid, "")).strip()
            accepted = {
                ans.strip() for ans in blank.get("expected_answers", [])
            }
            matched = raw_val in accepted
            if matched:
                hits += 1
            results.append(
                {
                    "blank_id": bid,
                    "submitted": raw_val,
                    "is_correct": matched,
                    "hint": None if matched else blank.get("hint"),
                }
            )
        score = round(hits / len(blanks), 4)
        passing = float(rubric.get("passing_score", 0.66))
        return score >= passing, score, {"blanks": results}

    if unit.unit_type == "debug_challenge":
        chosen_option = str(user_answer.get("selected_option_id", "")).strip()
        expected_option = str(content.get("correct_option_id", "")).strip()
        matched = bool(chosen_option and chosen_option == expected_option)
        return (
            matched,
            1.0 if matched else 0.0,
            {
                "selected_option_id": chosen_option,
                "correct_option_id": expected_option,
                "fix_explanation": content.get("fix_explanation", ""),
            },
        )

    result = grade_with_deterministic_rubric(
        summary_text=str(user_answer.get("summary_text", "")),
        content_json=content,
        rubric_json=rubric,
        experience_level=experience_level,
    )
    return result.passed, result.score, result.model_dump()


async def _upsert_card_state_with_fsrs(
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    unit_id: uuid.UUID,
    is_correct: bool,
    score: float,
    confidence_level: str,
    now: datetime,
):
    card_result = await session.execute(
        select(UserCardState).where(
            UserCardState.user_id == user_id,
            UserCardState.unit_id == unit_id,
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

    rating = score_to_fsrs_rating(is_correct=is_correct, score=score)
    schedule = default_fsrs_engine.schedule_review(
        card=card_input,
        rating=rating,
        confidence_level=confidence_level,  # type: ignore[arg-type]
        now=now,
    )

    if card_state is None:
        card_state = UserCardState(
            user_id=user_id,
            unit_id=unit_id,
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

    return schedule


@router.get(
    "/notebook/export",
    summary="Export the learner's personalized Study Notebook (Foundations, Blind Summaries & Doubts) as Markdown or PDF",
)
async def export_study_notebook_endpoint(
    format: Literal["markdown", "pdf"] = Query(default="markdown"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    payload_bytes, media_type, filename = await export_learner_study_notebook(
        session,
        current_user,
        export_format=format,
    )
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.get(
    "/{slug}/units",
    response_model=NodeStudyCycleResponse,
    summary="Return the 5-stage active learning units and science tips for a roadmap node",
)
async def get_node_study_units(
    slug: str,
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> NodeStudyCycleResponse:
    result = await session.execute(
        select(RoadmapNode)
        .options(selectinload(RoadmapNode.learning_units))
        .where(RoadmapNode.slug == slug)
    )
    node = result.scalar_one_or_none()
    if node is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Roadmap node '{slug}' not found.",
        )

    refs_result = await session.execute(select(ScienceRef))
    refs_by_tag = {
        ref.principle_tag: ScienceRefRead.model_validate(ref)
        for ref in refs_result.scalars().all()
    }

    pretest_completed = False
    pretest_unit = next(
        (u for u in node.learning_units if u.unit_type == "pretest"), None
    )
    if current_user is not None and pretest_unit is not None:
        attempt_result = await session.execute(
            select(AttemptLog.id)
            .where(
                AttemptLog.user_id == current_user.id,
                AttemptLog.unit_id == pretest_unit.id,
            )
            .limit(1)
        )
        pretest_completed = attempt_result.scalar_one_or_none() is not None

    units_payload: list[LearningUnitRead] = []
    for unit in node.learning_units:
        principle_tag = str(unit.rubric_json.get("principle_tag", ""))
        units_payload.append(
            LearningUnitRead(
                id=unit.id,
                node_id=unit.node_id,
                unit_type=unit.unit_type,  # type: ignore[arg-type]
                order_index=unit.order_index,
                content_json=unit.content_json,
                rubric_json=unit.rubric_json,
                science_ref=refs_by_tag.get(principle_tag),
            )
        )

    return NodeStudyCycleResponse(
        node_id=node.id,
        slug=node.slug,
        title=node.title,
        phase=node.phase,
        description=node.description,
        pretest_completed=pretest_completed,
        total_units=len(units_payload),
        units=units_payload,
    )


@router.post(
    "/pretest-anchor",
    response_model=PretestAnchorResponse,
    summary="Generate a short non-spoiling everyday analogy for a pretest question",
)
async def request_pretest_conceptual_anchor(
    payload: PretestAnchorRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> PretestAnchorResponse:
    unit_result = await session.execute(
        select(LearningUnit)
        .options(selectinload(LearningUnit.node))
        .where(LearningUnit.id == payload.unit_id)
    )
    unit = unit_result.scalar_one_or_none()
    if unit is None or unit.unit_type != "pretest":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pretest learning unit not found.",
        )

    questions: list[dict[str, Any]] = unit.content_json.get("questions", [])
    question_data = next(
        (q for q in questions if q.get("id") == payload.question_id), None
    )
    if question_data is None and payload.question_prompt:
        question_data = {
            "id": payload.question_id,
            "prompt": payload.question_prompt,
        }
    if question_data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Question '{payload.question_id}' not found in pretest unit.",
        )

    anchor = await generate_conceptual_anchor(
        question_id=payload.question_id,
        node_title=unit.node.title,
        question_data=question_data,
    )
    if current_user is not None:
        prompt_text = str(question_data.get("prompt", "")).strip()
        await upsert_learner_doubt(
            session,
            user_id=current_user.id,
            node=unit.node,
            unit=unit,
            phase=unit.node.phase,
            node_slug=unit.node.slug,
            node_title=unit.node.title,
            unit_type=unit.unit_type,
            exercise_label=format_exercise_label(
                unit.unit_type, unit.content_json
            ),
            source="anchor_request",
            concept_key=prompt_text or payload.question_id,
            concept_label=prompt_text[:95] if prompt_text else f"Dúvida no pré-teste ({unit.node.title})",
            detail=f"Analogia pedida: {anchor.analogy}",
            user_excerpt=prompt_text or None,
        )
        await session.commit()

    return PretestAnchorResponse(
        unit_id=unit.id,
        question_id=anchor.question_id,
        analogy=anchor.analogy,
        guiding_question=anchor.guiding_question,
        source_mode=anchor.source_mode,
        model_used=anchor.model_used,
    )


@router.post(
    "/pretest/generate",
    response_model=PretestGenerateResponse,
    summary="Generate 3 fresh RAG+MCP pretest questions with randomized A/B/C/D options",
)
async def generate_pretest_questions(
    payload: PretestGenerateRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> PretestGenerateResponse:
    unit = (
        await session.execute(
            select(LearningUnit)
            .options(selectinload(LearningUnit.node))
            .where(LearningUnit.id == payload.unit_id)
        )
    ).scalar_one_or_none()
    if unit is None or unit.unit_type != "pretest":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pretest learning unit not found.",
        )

    seed_questions: list[dict[str, Any]] = unit.content_json.get("questions", [])
    level = current_user.experience_level if current_user else "zero"
    result = await generate_dynamic_pretest_variant(
        session,
        unit_id=str(unit.id),
        node_slug=unit.node.slug,
        node_title=unit.node.title,
        phase=unit.node.phase,
        seed_questions=seed_questions,
        experience_level=level,
        avoid_prompts=payload.avoid_prompts,
    )
    return PretestGenerateResponse.model_validate(result)


@router.post(
    "/units/{unit_id}/attempts",
    response_model=AttemptSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a learner attempt, evaluate accuracy, and schedule card via FSRS v5",
)
async def submit_unit_attempt(
    unit_id: uuid.UUID,
    payload: AttemptSubmissionRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> AttemptSubmissionResponse:
    unit_result = await session.execute(
        select(LearningUnit)
        .options(selectinload(LearningUnit.node))
        .where(LearningUnit.id == unit_id)
    )
    unit = unit_result.scalar_one_or_none()
    if unit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Learning unit '{unit_id}' not found.",
        )

    is_correct, score, feedback = _evaluate_unit_attempt(
        unit, payload.user_answer, experience_level=current_user.experience_level
    )
    if (
        unit.unit_type == "faded_example"
        and score < 1.0
        and str(unit.content_json.get("language") or "python").strip().lower()
        == "python"
    ):
        submitted_blanks = payload.user_answer.get("blanks")
        if isinstance(submitted_blanks, dict):
            synthesized = _synthesize_faded_learner_code(
                unit.content_json, submitted_blanks
            )
            expected_code = _resolve_faded_expected_code(unit.content_json)
            if synthesized and expected_code:
                sbx = await run_python_in_sandbox(
                    synthesized,
                    expected_code=expected_code,
                    timeout_seconds=2.0,
                )
                if sbx.get("ok") and sbx.get("equivalence_passed"):
                    is_correct = True
                    score = 1.0
                    for item in feedback.get("blanks", []):
                        item["is_correct"] = True
                        item["hint"] = None
                    feedback["equivalence_verified"] = True
                    feedback["assertions"] = sbx.get("assertions", [])
    now = datetime.now(UTC)
    schedule = await _upsert_card_state_with_fsrs(
        session=session,
        user_id=current_user.id,
        unit_id=unit.id,
        is_correct=is_correct,
        score=score,
        confidence_level=payload.confidence_level,
        now=now,
    )

    calibration_alert: str | None = None
    if schedule.calibration.illusion_of_competence:
        calibration_alert = "illusion_of_competence"
        feedback["calibration_warning"] = schedule.calibration.message

    attempt = AttemptLog(
        user_id=current_user.id,
        unit_id=unit.id,
        user_answer=payload.user_answer,
        confidence_level=payload.confidence_level,
        is_correct=is_correct,
        score=score,
        ai_feedback=feedback,
        device_type=payload.device_type,
    )
    session.add(attempt)
    await record_doubts_from_unit_attempt(
        session,
        user_id=current_user.id,
        unit=unit,
        user_answer=payload.user_answer,
        is_correct=is_correct,
        feedback=feedback,
        seen_at=now,
    )
    await session.commit()
    await session.refresh(attempt)

    return AttemptSubmissionResponse(
        attempt_id=attempt.id,
        unit_id=unit.id,
        unit_type=unit.unit_type,  # type: ignore[arg-type]
        is_correct=is_correct,
        score=score,
        confidence_level=payload.confidence_level,
        calibration_alert=calibration_alert,
        fsrs_state=schedule.state,
        due_date=schedule.due_date,
        feedback=feedback,
        created_at=attempt.created_at,
    )


@router.post(
    "/evaluate-summary",
    response_model=EvaluateSummaryResponse,
    summary="Evaluate a Blind Summary via OpenRouter Structured Outputs (or deterministic rubric fallback)",
)
async def evaluate_blind_summary(
    payload: EvaluateSummaryRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> EvaluateSummaryResponse:
    if payload.unit_id is not None:
        unit_stmt = (
            select(LearningUnit)
            .options(selectinload(LearningUnit.node))
            .where(LearningUnit.id == payload.unit_id)
        )
    else:
        assert payload.node_slug is not None
        unit_stmt = (
            select(LearningUnit)
            .join(RoadmapNode, RoadmapNode.id == LearningUnit.node_id)
            .options(selectinload(LearningUnit.node))
            .where(
                RoadmapNode.slug == payload.node_slug.strip(),
                LearningUnit.unit_type == "blind_summary",
            )
        )

    unit = (await session.execute(unit_stmt)).scalar_one_or_none()
    if unit is None or unit.unit_type != "blind_summary":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Blind summary learning unit not found.",
        )

    # Ground open-ended evaluation via MCP tools + PostgreSQL pgvector RAG
    await tool_get_active_study_context(
        session,
        node_slug=unit.node.slug,
        unit_type="blind_summary",
    )
    vocab_ctx = await tool_get_allowed_vocabulary(
        session,
        max_phase=unit.node.phase,
        node_slug=unit.node.slug,
    )
    rag_docs = await tool_search_official_docs(
        session,
        query=f"{unit.node.title} {payload.summary_text}",
        max_phase=unit.node.phase,
        allowed_node_slugs=vocab_ctx.get("allowed_node_slugs"),
        top_k=3,
    )
    mcp_tools_used = [
        "get_active_study_context",
        "get_allowed_vocabulary",
        "search_official_docs",
    ]

    try:
        evaluation = await grade_blind_summary(
            summary_text=payload.summary_text,
            node_title=unit.node.title,
            content_json=unit.content_json,
            rubric_json=unit.rubric_json,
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

    now = datetime.now(UTC)
    schedule = await _upsert_card_state_with_fsrs(
        session=session,
        user_id=current_user.id,
        unit_id=unit.id,
        is_correct=evaluation.passed,
        score=evaluation.score,
        confidence_level=payload.confidence_level,
        now=now,
    )

    attempt = AttemptLog(
        user_id=current_user.id,
        unit_id=unit.id,
        user_answer={"summary_text": payload.summary_text},
        confidence_level=payload.confidence_level,
        is_correct=evaluation.passed,
        score=evaluation.score,
        ai_feedback=evaluation.model_dump(),
        device_type=payload.device_type,
    )
    session.add(attempt)
    await record_doubts_from_summary_payload(
        session,
        user_id=current_user.id,
        unit=unit,
        summary_text=payload.summary_text,
        feedback=evaluation.model_dump(),
        is_review=False,
        seen_at=now,
    )
    await session.commit()
    await session.refresh(attempt)

    ref_result = await session.execute(
        select(ScienceRef).where(
            ScienceRef.principle_tag == "self_explanation"
        )
    )
    science_ref = ref_result.scalar_one_or_none()

    return EvaluateSummaryResponse(
        attempt_id=attempt.id,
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
        calibration_status=schedule.calibration.status,
        illusion_of_competence=schedule.calibration.illusion_of_competence,
        fsrs_due_date=schedule.due_date,
        science_ref=(
            ScienceRefRead.model_validate(science_ref)
            if science_ref is not None
            else None
        ),
        mcp_tools_used=evaluation.mcp_tools_used,
        rag_citations=evaluation.rag_citations,
    )


@router.post(
    "/run-python",
    response_model=RunPythonSandboxResponse,
    summary="Execute learner Python code safely inside an AST-guarded, timeout-bounded sandbox",
)
async def execute_learner_python_code(
    payload: RunPythonSandboxRequest,
    session: AsyncSession = Depends(get_db_session),
) -> RunPythonSandboxResponse:
    expected_code: str | None = None
    if payload.unit_id is not None:
        unit = (
            await session.execute(
                select(LearningUnit).where(LearningUnit.id == payload.unit_id)
            )
        ).scalar_one_or_none()
        if unit is not None and unit.unit_type == "faded_example":
            expected_code = _resolve_faded_expected_code(unit.content_json)

    result = await run_python_in_sandbox(
        payload.code,
        expected_code=expected_code,
        timeout_seconds=2.0,
    )
    return RunPythonSandboxResponse(**result)


@router.post(
    "/run-sql",
    response_model=RunSqlSandboxResponse,
    summary="Execute learner SQL safely inside an isolated in-memory SQLite relational sandbox",
)
async def execute_learner_sql_code(
    payload: RunSqlSandboxRequest,
) -> RunSqlSandboxResponse:
    result = run_sql_in_sandbox(payload.sql, timeout_seconds=1.5)
    return RunSqlSandboxResponse(**result)

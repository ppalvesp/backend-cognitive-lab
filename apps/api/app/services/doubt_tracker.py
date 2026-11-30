import hashlib
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import asc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.progress import AttemptLog, LearnerDoubt
from app.models.roadmap import LearningUnit, RoadmapNode

PHASE_TITLES: dict[int, str] = {
    0: "Fundações Mentais (Ponto de Partida Zero)",
    1: "Base da Web e Ferramentas",
    2: "Dados, APIs e Segurança — Núcleo Empregável",
    3: "Qualidade e Produção",
    4: "Arquitetura e Escala",
    5: "IA no Desenvolvimento Backend",
}

STAGE_LABELS: dict[str, str] = {
    "pretest": "Etapa 1 · Pré-teste",
    "worked_example": "Etapa 2 · Exemplo Resolvido",
    "faded_example": "Etapa 3 · Completar o Código",
    "blind_summary": "Etapa 4 · Resumo Cego",
    "debug_challenge": "Etapa 5 · Desafio de Debug",
}


def format_phase_title(phase: int) -> str:
    base = PHASE_TITLES.get(phase, f"Fase {phase}")
    return f"Fase {phase} · {base}"


def format_exercise_label(
    unit_type: str,
    content_json: dict[str, Any] | None = None,
    *,
    is_review: bool = False,
) -> str:
    stage = STAGE_LABELS.get(unit_type, "Atividade Prática")
    raw_title = str((content_json or {}).get("title", "")).strip()
    # Strip redundant prefixes like "Worked Example: " or "Resumo Cego: "
    cleaned_title = re.sub(
        r"^(Pretest|Pré-teste|Worked Example|Faded Example|Resumo Cego|Desafio de Debug)\s*:\s*",
        "",
        raw_title,
        flags=re.IGNORECASE,
    ).strip()

    prefix = f"Revisão do Dia ({stage})" if is_review else stage
    if cleaned_title:
        return f"{prefix} — {cleaned_title}"[:220]
    return prefix[:220]


def _slug_key(text: str, max_len: int = 80) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    ascii_only = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    if not cleaned:
        cleaned = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    if len(cleaned) <= max_len:
        return cleaned
    digest = hashlib.sha1(cleaned.encode("utf-8")).hexdigest()[:8]
    return f"{cleaned[: max_len - 9]}-{digest}"


def _clean_markdown(text: str) -> str:
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def _summarize_concept_from_text(text: str, fallback: str) -> str:
    cleaned = _clean_markdown(text)
    if not cleaned:
        return fallback
    if len(cleaned) <= 95:
        return cleaned
    return f"{cleaned[:92].rstrip()}..."


async def upsert_learner_doubt(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    node: RoadmapNode | None,
    unit: LearningUnit | None,
    phase: int,
    node_slug: str,
    node_title: str,
    unit_type: str,
    exercise_label: str,
    source: str,
    concept_key: str,
    concept_label: str,
    detail: str,
    user_excerpt: str | None = None,
    seen_at: datetime | None = None,
    seen_cache: dict[str, LearnerDoubt] | None = None,
) -> LearnerDoubt:
    now = seen_at or datetime.now(UTC)
    dedup_key = f"{node_slug}::{unit_type}::{_slug_key(concept_key)}"[:220]

    existing: LearnerDoubt | None = None
    if seen_cache is not None and dedup_key in seen_cache:
        existing = seen_cache[dedup_key]
    else:
        existing = (
            await session.execute(
                select(LearnerDoubt).where(
                    LearnerDoubt.user_id == user_id,
                    LearnerDoubt.dedup_key == dedup_key,
                )
            )
        ).scalar_one_or_none()

    clean_label = _clean_markdown(concept_label)[:220] or "Conceito em revisão"
    clean_detail = detail.strip() or "Ponto de atenção registrado durante o estudo."
    clean_excerpt = (
        user_excerpt.strip()[:1200]
        if user_excerpt and user_excerpt.strip()
        else None
    )

    if existing is not None:
        existing.occurrences = int(existing.occurrences or 1) + 1
        existing.last_seen_at = now
        existing.detail = clean_detail
        existing.exercise_label = exercise_label[:220]
        if clean_excerpt:
            existing.user_excerpt = clean_excerpt
        if (
            existing.status == "resolved"
            and source in ("mistake", "conceptual_gap", "misconception")
        ):
            existing.status = "open"
            existing.resolved_at = None
        if seen_cache is not None:
            seen_cache[dedup_key] = existing
        return existing

    doubt = LearnerDoubt(
        user_id=user_id,
        node_id=node.id if node is not None else None,
        unit_id=unit.id if unit is not None else None,
        dedup_key=dedup_key,
        phase=phase,
        phase_title=format_phase_title(phase),
        node_slug=node_slug[:120],
        node_title=node_title[:180],
        unit_type=unit_type[:32],
        exercise_label=exercise_label[:220],
        source=source,
        concept_label=clean_label,
        detail=clean_detail,
        user_excerpt=clean_excerpt,
        occurrences=1,
        status="open",
        first_seen_at=now,
        last_seen_at=now,
    )
    session.add(doubt)
    if seen_cache is not None:
        seen_cache[dedup_key] = doubt
    return doubt


async def record_doubts_from_unit_attempt(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    unit: LearningUnit,
    user_answer: dict[str, Any],
    is_correct: bool,
    feedback: dict[str, Any],
    seen_at: datetime | None = None,
    seen_cache: dict[str, LearnerDoubt] | None = None,
) -> list[LearnerDoubt]:
    node = unit.node
    content = unit.content_json or {}
    exercise_label = format_exercise_label(unit.unit_type, content)
    recorded: list[LearnerDoubt] = []

    if unit.unit_type == "pretest":
        questions_fb: list[dict[str, Any]] = feedback.get("questions", [])
        seed_questions = {
            str(q.get("id")): q for q in content.get("questions", [])
        }
        for q_fb in questions_fb:
            if q_fb.get("is_correct", True):
                continue
            qid = str(q_fb.get("question_id", ""))
            seed_q = seed_questions.get(qid, {})
            prompt_text = str(
                q_fb.get("prompt") or seed_q.get("prompt") or ""
            ).strip()
            explanation = str(
                q_fb.get("explanation") or seed_q.get("explanation") or ""
            ).strip()
            chosen_id = str(q_fb.get("selected_option_id") or "")
            chosen_text = ""
            for opt in seed_q.get("options", []):
                if str(opt.get("id")) == chosen_id:
                    chosen_text = str(opt.get("text", "")).strip()
                    break

            concept_label = _summarize_concept_from_text(
                prompt_text,
                fallback=f"Questão diagnóstica ({node.title})",
            )
            detail = (
                explanation
                or "Questão respondida incorretamente no pré-teste diagnóstico."
            )
            excerpt = (
                f"Alternativa marcada ({chosen_id.upper()}): {chosen_text}"
                if chosen_text
                else (
                    f"Alternativa marcada: {chosen_id.upper()}"
                    if chosen_id
                    else None
                )
            )
            doubt = await upsert_learner_doubt(
                session,
                user_id=user_id,
                node=node,
                unit=unit,
                phase=node.phase,
                node_slug=node.slug,
                node_title=node.title,
                unit_type=unit.unit_type,
                exercise_label=exercise_label,
                source="mistake",
                concept_key=prompt_text or qid,
                concept_label=concept_label,
                detail=detail,
                user_excerpt=excerpt,
                seen_at=seen_at,
                seen_cache=seen_cache,
            )
            recorded.append(doubt)
        return recorded

    if unit.unit_type == "faded_example":
        blanks_fb: list[dict[str, Any]] = feedback.get("blanks", [])
        blanks_by_id = {
            str(b.get("id")): b for b in content.get("blanks", [])
        }
        for b_fb in blanks_fb:
            if b_fb.get("is_correct", True):
                continue
            bid = str(b_fb.get("blank_id", ""))
            blank_cfg = blanks_by_id.get(bid, {})
            expected_list = [
                str(a).strip() for a in blank_cfg.get("expected_answers", []) if str(a).strip()
            ]
            expected_repr = expected_list[0] if expected_list else bid
            hint = str(
                b_fb.get("hint") or blank_cfg.get("hint") or ""
            ).strip()
            submitted_val = str(b_fb.get("submitted", "")).strip()

            concept_label = f"Preenchimento de código: `{expected_repr}`"
            detail = (
                hint
                or f"Era esperado `{expected_repr}` para completar corretamente o fluxo desta etapa."
            )
            excerpt = (
                f"Você digitou: `{submitted_val}`"
                if submitted_val
                else "Lacuna deixada em branco"
            )
            doubt = await upsert_learner_doubt(
                session,
                user_id=user_id,
                node=node,
                unit=unit,
                phase=node.phase,
                node_slug=node.slug,
                node_title=node.title,
                unit_type=unit.unit_type,
                exercise_label=exercise_label,
                source="mistake",
                concept_key=f"blank-{bid}-{expected_repr}",
                concept_label=concept_label,
                detail=detail,
                user_excerpt=excerpt,
                seen_at=seen_at,
                seen_cache=seen_cache,
            )
            recorded.append(doubt)
        return recorded

    if unit.unit_type == "debug_challenge":
        if not is_correct:
            chosen_id = str(
                feedback.get("selected_option_id")
                or user_answer.get("selected_option_id")
                or ""
            ).strip()
            chosen_text = ""
            for opt in content.get("options", []):
                if str(opt.get("id")) == chosen_id:
                    chosen_text = str(opt.get("text", "")).strip()
                    break

            raw_title = str(content.get("title", "")).strip()
            cleaned_title = re.sub(
                r"^Desafio de Debug\s*:\s*",
                "",
                raw_title,
                flags=re.IGNORECASE,
            ).strip()
            concept_label = cleaned_title or f"Diagnóstico de bug em {node.title}"
            detail = (
                str(
                    feedback.get("fix_explanation")
                    or content.get("fix_explanation")
                    or content.get("incident_context")
                    or ""
                ).strip()
                or "Hipótese incorreta ao diagnosticar a causa raiz do bug."
            )
            excerpt = (
                f"Hipótese escolhida ({chosen_id.upper()}): {chosen_text}"
                if chosen_text
                else None
            )
            doubt = await upsert_learner_doubt(
                session,
                user_id=user_id,
                node=node,
                unit=unit,
                phase=node.phase,
                node_slug=node.slug,
                node_title=node.title,
                unit_type=unit.unit_type,
                exercise_label=exercise_label,
                source="mistake",
                concept_key=f"debug-{unit.id}",
                concept_label=concept_label,
                detail=detail,
                user_excerpt=excerpt,
                seen_at=seen_at,
                seen_cache=seen_cache,
            )
            recorded.append(doubt)
        return recorded

    if unit.unit_type == "blind_summary":
        return await record_doubts_from_summary_payload(
            session,
            user_id=user_id,
            unit=unit,
            summary_text=str(user_answer.get("summary_text", "")),
            feedback=feedback,
            is_review=False,
            seen_at=seen_at,
            seen_cache=seen_cache,
        )

    return recorded


async def record_doubts_from_summary_payload(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    unit: LearningUnit,
    summary_text: str,
    feedback: dict[str, Any],
    is_review: bool = False,
    seen_at: datetime | None = None,
    seen_cache: dict[str, LearnerDoubt] | None = None,
) -> list[LearnerDoubt]:
    node = unit.node
    exercise_label = format_exercise_label(
        unit.unit_type, unit.content_json, is_review=is_review
    )
    recorded: list[LearnerDoubt] = []

    breakdown: list[dict[str, Any]] = feedback.get("concept_breakdown", [])
    uncovered_details: set[str] = set()

    for item in breakdown:
        covered = bool(item.get("covered", False))
        if covered:
            continue
        cid = str(item.get("concept_id") or item.get("label") or "concept")
        label = str(item.get("label") or "Conceito pendente").strip()
        gap_text = str(
            item.get("evidence_or_gap")
            or "Conceito não demonstrado completamente na explicação."
        ).strip()
        uncovered_details.add(gap_text)

        doubt = await upsert_learner_doubt(
            session,
            user_id=user_id,
            node=node,
            unit=unit,
            phase=node.phase,
            node_slug=node.slug,
            node_title=node.title,
            unit_type=unit.unit_type,
            exercise_label=exercise_label,
            source="conceptual_gap",
            concept_key=f"concept-{cid}",
            concept_label=label,
            detail=gap_text,
            user_excerpt=summary_text,
            seen_at=seen_at,
            seen_cache=seen_cache,
        )
        recorded.append(doubt)

    for gap in feedback.get("conceptual_gaps", []) or []:
        gap_str = str(gap).strip()
        if not gap_str or gap_str in uncovered_details:
            continue
        doubt = await upsert_learner_doubt(
            session,
            user_id=user_id,
            node=node,
            unit=unit,
            phase=node.phase,
            node_slug=node.slug,
            node_title=node.title,
            unit_type=unit.unit_type,
            exercise_label=exercise_label,
            source="conceptual_gap",
            concept_key=f"gap-{gap_str[:60]}",
            concept_label=_summarize_concept_from_text(
                gap_str, fallback=f"Lacuna conceitual em {node.title}"
            ),
            detail=gap_str,
            user_excerpt=summary_text,
            seen_at=seen_at,
            seen_cache=seen_cache,
        )
        recorded.append(doubt)

    for misc in feedback.get("detected_misconceptions", []) or []:
        misc_str = str(misc).strip()
        if not misc_str:
            continue
        doubt = await upsert_learner_doubt(
            session,
            user_id=user_id,
            node=node,
            unit=unit,
            phase=node.phase,
            node_slug=node.slug,
            node_title=node.title,
            unit_type=unit.unit_type,
            exercise_label=exercise_label,
            source="misconception",
            concept_key=f"misc-{misc_str[:60]}",
            concept_label=_summarize_concept_from_text(
                misc_str, fallback=f"Imprecisão técnica em {node.title}"
            ),
            detail=misc_str,
            user_excerpt=summary_text,
            seen_at=seen_at,
            seen_cache=seen_cache,
        )
        recorded.append(doubt)

    return recorded


async def record_doubt_from_review_grade(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    unit: LearningUnit,
    rating: int,
    illusion_of_competence: bool,
    calibration_message: str,
    user_answer: dict[str, Any],
    seen_at: datetime | None = None,
    seen_cache: dict[str, LearnerDoubt] | None = None,
) -> LearnerDoubt | None:
    if rating > 2 and not illusion_of_competence:
        return None

    node = unit.node
    content = unit.content_json or {}
    exercise_label = format_exercise_label(
        unit.unit_type, content, is_review=True
    )
    raw_title = str(content.get("title", "")).strip()
    concept_label = (
        re.sub(
            r"^(Pretest|Pré-teste|Worked Example|Faded Example|Resumo Cego|Desafio de Debug)\s*:\s*",
            "",
            raw_title,
            flags=re.IGNORECASE,
        ).strip()
        or node.title
    )
    if rating == 1:
        detail = (
            f"Marcado como 'Esqueci' na fila de revisão espaçada. {calibration_message}".strip()
        )
    else:
        detail = (
            f"Recuperação com dificuldade na revisão espaçada. {calibration_message}".strip()
        )

    discursive = str(user_answer.get("discursive_answer", "")).strip()
    return await upsert_learner_doubt(
        session,
        user_id=user_id,
        node=node,
        unit=unit,
        phase=node.phase,
        node_slug=node.slug,
        node_title=node.title,
        unit_type=unit.unit_type,
        exercise_label=exercise_label,
        source="mistake",
        concept_key=f"review-lapse-{unit.id}",
        concept_label=concept_label,
        detail=detail,
        user_excerpt=discursive or None,
        seen_at=seen_at,
        seen_cache=seen_cache,
    )


async def backfill_doubts_from_attempt_logs(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> int:
    """One-time idempotent backfill so past mistakes in attempt_logs appear in Dúvidas."""
    existing_count = int(
        (
            await session.execute(
                select(func.count(LearnerDoubt.id)).where(
                    LearnerDoubt.user_id == user_id
                )
            )
        ).scalar_one()
        or 0
    )
    if existing_count > 0:
        return 0

    attempts = list(
        (
            await session.execute(
                select(AttemptLog)
                .options(
                    selectinload(AttemptLog.unit).selectinload(
                        LearningUnit.node
                    )
                )
                .where(AttemptLog.user_id == user_id)
                .order_by(asc(AttemptLog.created_at))
            )
        )
        .scalars()
        .all()
    )
    if not attempts:
        return 0

    seen_cache: dict[str, LearnerDoubt] = {}
    created = 0
    for att in attempts:
        unit = att.unit
        if unit is None or unit.node is None:
            continue
        feedback = att.ai_feedback or {}
        user_ans = att.user_answer or {}

        if "fsrs_rating" in user_ans and "concept_breakdown" not in feedback:
            rating = int(user_ans.get("fsrs_rating") or 3)
            d = await record_doubt_from_review_grade(
                session,
                user_id=user_id,
                unit=unit,
                rating=rating,
                illusion_of_competence=bool(
                    feedback.get("illusion_of_competence", False)
                ),
                calibration_message=str(feedback.get("message", "")),
                user_answer=user_ans,
                seen_at=att.created_at,
                seen_cache=seen_cache,
            )
            if d is not None:
                created += 1
        elif "concept_breakdown" in feedback:
            summary_txt = str(
                user_ans.get("summary_text")
                or user_ans.get("discursive_answer")
                or ""
            )
            items = await record_doubts_from_summary_payload(
                session,
                user_id=user_id,
                unit=unit,
                summary_text=summary_txt,
                feedback=feedback,
                is_review="discursive_answer" in user_ans,
                seen_at=att.created_at,
                seen_cache=seen_cache,
            )
            created += len(items)
        else:
            items = await record_doubts_from_unit_attempt(
                session,
                user_id=user_id,
                unit=unit,
                user_answer=user_ans,
                is_correct=att.is_correct,
                feedback=feedback,
                seen_at=att.created_at,
                seen_cache=seen_cache,
            )
            created += len(items)

    if created > 0:
        await session.commit()
    return created

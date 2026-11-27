from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user
from app.models.progress import AttemptLog, UserCardState
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.user import User
from app.routers.roadmap import PHASE_TITLES
from app.schemas.dashboard import (
    CalibrationSummary,
    ConfidenceTierMetric,
    CoolingCardItem,
    PhaseProgressItem,
    RetentionCurvePoint,
    RetentionDashboardResponse,
    StudyHistoryItem,
)
from app.services.fsrs_engine import FSRSEngine

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

CURVE_OFFSETS: tuple[tuple[int, str], ...] = (
    (0, "Hoje"),
    (1, "+1d"),
    (3, "+3d"),
    (7, "+7d"),
    (14, "+14d"),
    (30, "+30d"),
)

EXPECTED_CONFIDENCE_ACCURACY: dict[str, float] = {
    "low": 0.35,
    "medium": 0.68,
    "high": 0.92,
}


@router.get(
    "/retention",
    response_model=RetentionDashboardResponse,
    summary="Compute learner retention curve, cooling cards, phase progress, and calibration index",
)
async def get_retention_dashboard(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> RetentionDashboardResponse:
    now = datetime.now(UTC)

    # 1. Roadmap nodes & unit counts for phase progress
    nodes = list(
        (
            await session.execute(
                select(RoadmapNode).order_by(RoadmapNode.phase.asc())
            )
        )
        .scalars()
        .all()
    )
    unit_counts_rows = (
        await session.execute(
            select(LearningUnit.node_id, func.count(LearningUnit.id)).group_by(
                LearningUnit.node_id
            )
        )
    ).all()
    unit_counts = {node_id: int(cnt) for node_id, cnt in unit_counts_rows}

    # 2. Fetch all user attempts (chronological desc)
    attempts = list(
        (
            await session.execute(
                select(AttemptLog)
                .options(
                    selectinload(AttemptLog.unit).selectinload(
                        LearningUnit.node
                    )
                )
                .where(AttemptLog.user_id == current_user.id)
                .order_by(desc(AttemptLog.created_at))
            )
        )
        .scalars()
        .all()
    )

    attempted_types_by_node: dict[object, set[str]] = {}
    passed_types_by_node: dict[object, set[str]] = {}

    for att in attempts:
        nid = att.unit.node_id
        attempted_types_by_node.setdefault(nid, set()).add(att.unit.unit_type)
        if att.is_correct:
            passed_types_by_node.setdefault(nid, set()).add(att.unit.unit_type)

    phase_progress: list[PhaseProgressItem] = []
    for phase_num in range(0, 6):
        p_nodes = [n for n in nodes if n.phase == phase_num]
        started = sum(1 for n in p_nodes if n.id in attempted_types_by_node)
        mastered = sum(
            1
            for n in p_nodes
            if unit_counts.get(n.id, 0) > 0
            and len(passed_types_by_node.get(n.id, set()))
            >= min(5, unit_counts.get(n.id, 0))
        )
        # Weight mastered nodes 100% and in-progress nodes proportionally among seeded/total
        seeded_in_phase = sum(
            1 for n in p_nodes if unit_counts.get(n.id, 0) > 0
        )
        denom = max(1, seeded_in_phase if seeded_in_phase > 0 else len(p_nodes))
        progress_units = sum(
            len(passed_types_by_node.get(n.id, set()))
            / max(1, unit_counts.get(n.id, 5))
            for n in p_nodes
            if unit_counts.get(n.id, 0) > 0
        )
        pct = round(min(100.0, (progress_units / denom) * 100.0), 1)
        phase_progress.append(
            PhaseProgressItem(
                phase=phase_num,
                title=PHASE_TITLES.get(phase_num, f"Fase {phase_num}"),
                total_nodes=len(p_nodes),
                started_nodes=started,
                mastered_nodes=mastered,
                completion_pct=pct,
            )
        )

    # 3. Active FSRS cards, cooling list, and 30-day projected retention curve
    cards = list(
        (
            await session.execute(
                select(UserCardState)
                .options(
                    selectinload(UserCardState.unit).selectinload(
                        LearningUnit.node
                    )
                )
                .where(UserCardState.user_id == current_user.id)
            )
        )
        .scalars()
        .all()
    )

    cooling_cards: list[CoolingCardItem] = []
    elapsed_by_card: list[tuple[UserCardState, float]] = []
    due_now_count = 0

    for card in cards:
        due_dt = (
            card.due_date
            if card.due_date.tzinfo is not None
            else card.due_date.replace(tzinfo=UTC)
        )
        if due_dt <= now:
            due_now_count += 1

        ref_dt = card.last_reviewed_at or due_dt
        if ref_dt.tzinfo is None:
            ref_dt = ref_dt.replace(tzinfo=UTC)
        elapsed_days = max(0.0, (now - ref_dt).total_seconds() / 86400.0)
        elapsed_by_card.append((card, elapsed_days))

        r_now = FSRSEngine.compute_retrievability(card.stability, elapsed_days)
        cooling_cards.append(
            CoolingCardItem(
                unit_id=card.unit_id,
                node_slug=card.unit.node.slug,
                node_title=card.unit.node.title,
                phase=card.unit.node.phase,
                unit_type=card.unit.unit_type,  # type: ignore[arg-type]
                state=card.state,  # type: ignore[arg-type]
                stability=round(card.stability, 2),
                difficulty=round(card.difficulty, 2),
                retrievability_pct=round(r_now * 100.0, 1),
                due_date=due_dt,
                is_overdue=due_dt <= now,
            )
        )

    cooling_cards.sort(
        key=lambda item: (item.retrievability_pct, -item.difficulty)
    )

    retention_curve: list[RetentionCurvePoint] = []
    for day_offset, label in CURVE_OFFSETS:
        if not elapsed_by_card:
            est_pct = 100.0 if day_offset == 0 else 0.0
        else:
            avg_r = sum(
                FSRSEngine.compute_retrievability(
                    c.stability, elapsed + day_offset
                )
                for c, elapsed in elapsed_by_card
            ) / len(elapsed_by_card)
            est_pct = round(avg_r * 100.0, 1)
        retention_curve.append(
            RetentionCurvePoint(
                day_offset=day_offset,
                label=label,
                estimated_retention_pct=est_pct,
            )
        )

    avg_retrievability_pct = (
        retention_curve[0].estimated_retention_pct
        if elapsed_by_card
        else 0.0
    )

    # 4. Metacognitive calibration index & tier breakdown
    tier_buckets: dict[str, list[AttemptLog]] = {
        "low": [],
        "medium": [],
        "high": [],
    }
    illusion_count = 0
    underconfident_count = 0
    squared_errors: list[float] = []

    for att in attempts:
        conf = att.confidence_level
        tier_buckets.setdefault(conf, []).append(att)
        if not att.is_correct and conf == "high":
            illusion_count += 1
        elif att.is_correct and conf == "low":
            underconfident_count += 1

        expected_prob = EXPECTED_CONFIDENCE_ACCURACY.get(conf, 0.68)
        observed = 1.0 if att.is_correct else 0.0
        squared_errors.append((expected_prob - observed) ** 2)

    total_attempts = len(attempts)
    overall_acc_pct = (
        round(
            (sum(1 for a in attempts if a.is_correct) / total_attempts) * 100.0,
            1,
        )
        if total_attempts > 0
        else 0.0
    )
    brier_mean = (
        sum(squared_errors) / total_attempts if total_attempts > 0 else 0.0
    )
    calibration_index = (
        round(max(0.0, min(100.0, (1.0 - brier_mean) * 100.0)), 1)
        if total_attempts > 0
        else 100.0
    )

    tiers: list[ConfidenceTierMetric] = []
    for level in ("low", "medium", "high"):
        bucket = tier_buckets[level]
        acc = (
            round(
                (sum(1 for a in bucket if a.is_correct) / len(bucket)) * 100.0,
                1,
            )
            if bucket
            else 0.0
        )
        tiers.append(
            ConfidenceTierMetric(
                confidence_level=level,  # type: ignore[arg-type]
                attempts=len(bucket),
                accuracy_pct=acc,
                expected_pct=round(
                    EXPECTED_CONFIDENCE_ACCURACY[level] * 100.0, 1
                ),
            )
        )

    recent_history = [
        StudyHistoryItem(
            attempt_id=att.id,
            node_slug=att.unit.node.slug,
            node_title=att.unit.node.title,
            unit_type=att.unit.unit_type,  # type: ignore[arg-type]
            score=round(att.score, 2),
            is_correct=att.is_correct,
            confidence_level=att.confidence_level,  # type: ignore[arg-type]
            illusion_of_competence=(
                not att.is_correct and att.confidence_level == "high"
            ),
            device_type=att.device_type,  # type: ignore[arg-type]
            created_at=att.created_at,
        )
        for att in attempts[:15]
    ]

    return RetentionDashboardResponse(
        generated_at=now,
        active_cards_count=len(cards),
        due_now_count=due_now_count,
        average_retrievability_pct=avg_retrievability_pct,
        phase_progress=phase_progress,
        retention_curve=retention_curve,
        cooling_cards=cooling_cards[:10],
        calibration=CalibrationSummary(
            calibration_index=calibration_index,
            total_attempts=total_attempts,
            overall_accuracy_pct=overall_acc_pct,
            illusion_of_competence_count=illusion_count,
            underconfident_count=underconfident_count,
            tiers=tiers,
        ),
        recent_history=recent_history,
    )

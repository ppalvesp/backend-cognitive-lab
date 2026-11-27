from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_optional_current_user
from app.models.progress import AttemptLog
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.user import User
from app.routers.auth import get_recommendation_for_level
from app.schemas.roadmap import (
    LearningUnitBrief,
    PhaseSummary,
    RoadmapEdge,
    RoadmapGraphResponse,
    RoadmapNodeDetail,
    RoadmapNodeSummary,
)

router = APIRouter(prefix="/roadmap", tags=["roadmap"])

PHASE_TITLES: dict[int, str] = {
    0: "Fundações Mentais (Ponto de Partida Zero)",
    1: "Base da Web e Ferramentas",
    2: "Dados, APIs e Segurança — Núcleo Empregável",
    3: "Qualidade e Produção",
    4: "Arquitetura e Escala",
    5: "IA no Desenvolvimento Backend",
}


@router.get(
    "",
    response_model=RoadmapGraphResponse,
    summary="List the full Backend Developer Roadmap (2026) graph including Phase 0 foundations",
)
async def list_roadmap_graph(
    session: AsyncSession = Depends(get_db_session),
    current_user: User | None = Depends(get_optional_current_user),
) -> RoadmapGraphResponse:
    nodes_result = await session.execute(
        select(RoadmapNode).order_by(
            RoadmapNode.phase.asc(),
            RoadmapNode.position_y.asc(),
            RoadmapNode.position_x.asc(),
        )
    )
    nodes = list(nodes_result.scalars().all())

    unit_counts_result = await session.execute(
        select(LearningUnit.node_id, func.count(LearningUnit.id)).group_by(
            LearningUnit.node_id
        )
    )
    unit_counts = {
        node_id: int(count) for node_id, count in unit_counts_result.all()
    }

    attempted_units_by_node: dict[str, set[str]] = {}
    passed_units_by_node: dict[str, set[str]] = {}
    slug_by_node_id = {node.id: node.slug for node in nodes}

    if current_user is not None:
        user_attempts_result = await session.execute(
            select(
                LearningUnit.node_id,
                LearningUnit.unit_type,
                AttemptLog.is_correct,
            )
            .join(AttemptLog, AttemptLog.unit_id == LearningUnit.id)
            .where(AttemptLog.user_id == current_user.id)
        )
        for node_id, unit_type, is_correct in user_attempts_result.all():
            slug = slug_by_node_id.get(node_id)
            if not slug:
                continue
            attempted_units_by_node.setdefault(slug, set()).add(unit_type)
            if is_correct:
                passed_units_by_node.setdefault(slug, set()).add(unit_type)

    mastered_slugs = {
        node.slug
        for node in nodes
        if unit_counts.get(node.id, 0) > 0
        and len(passed_units_by_node.get(node.slug, set()))
        >= min(5, unit_counts.get(node.id, 0))
    }

    learner_level = (
        current_user.experience_level
        if current_user is not None
        else "beginner"
    )
    recommended_phase, recommended_start_slug, _ = get_recommendation_for_level(
        learner_level
    )
    has_phase0_progress = any(
        node.phase == 0 and node.slug in attempted_units_by_node
        for node in nodes
    )
    phase_0_unlocked = learner_level == "zero" or has_phase0_progress

    node_summaries: list[RoadmapNodeSummary] = []
    edges: list[RoadmapEdge] = []
    phase_buckets: dict[int, list[RoadmapNodeSummary]] = {
        p: [] for p in range(0, 6)
    }
    slug_set = {n.slug for n in nodes}

    for node in nodes:
        units_count = unit_counts.get(node.id, 0)
        if node.slug in mastered_slugs:
            mastery_status = "mastered"
        elif node.slug in attempted_units_by_node:
            mastery_status = "in_progress"
        elif node.phase == 0:
            mastery_status = "available" if phase_0_unlocked else "locked"
        elif (
            current_user is not None
            and node.prerequisites
            and any(prereq not in mastered_slugs for prereq in node.prerequisites)
        ):
            mastery_status = "available" if node.phase == 1 else "locked"
        else:
            mastery_status = "available"

        summary = RoadmapNodeSummary(
            id=node.id,
            slug=node.slug,
            title=node.title,
            phase=node.phase,
            description=node.description,
            prerequisites=node.prerequisites,
            is_core=node.is_core,
            position_x=node.position_x,
            position_y=node.position_y,
            available_units_count=units_count,
            is_recommended_start=node.slug == recommended_start_slug,
            mastery_status=mastery_status,  # type: ignore[arg-type]
        )
        node_summaries.append(summary)
        phase_buckets.setdefault(node.phase, []).append(summary)

        for prereq_slug in node.prerequisites:
            edges.append(
                RoadmapEdge(
                    id=f"{prereq_slug}->{node.slug}",
                    source=prereq_slug,
                    target=node.slug,
                )
            )

    # Visual bridge connecting Phase 0 capstone into Phase 1 entry node
    if "developer-ecosystem" in slug_set and "internet-basics" in slug_set:
        bridge_id = "developer-ecosystem->internet-basics"
        if not any(e.id == bridge_id for e in edges):
            edges.append(
                RoadmapEdge(
                    id=bridge_id,
                    source="developer-ecosystem",
                    target="internet-basics",
                )
            )

    phases = [
        PhaseSummary(
            phase=phase_num,
            title=PHASE_TITLES.get(phase_num, f"Fase {phase_num}"),
            total_nodes=len(bucket),
            seeded_nodes=sum(
                1 for item in bucket if item.available_units_count > 0
            ),
        )
        for phase_num, bucket in sorted(phase_buckets.items())
    ]

    return RoadmapGraphResponse(
        total_nodes=len(node_summaries),
        total_seeded_units=sum(unit_counts.values()),
        recommended_phase=recommended_phase,
        recommended_start_slug=recommended_start_slug,
        phase_0_unlocked=phase_0_unlocked,
        phases=phases,
        nodes=node_summaries,
        edges=edges,
    )


@router.get(
    "/{slug}",
    response_model=RoadmapNodeDetail,
    summary="Retrieve metadata and available learning units for a specific roadmap node",
)
async def get_roadmap_node(
    slug: str,
    session: AsyncSession = Depends(get_db_session),
) -> RoadmapNodeDetail:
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

    units_brief = [
        LearningUnitBrief.model_validate(unit) for unit in node.learning_units
    ]
    return RoadmapNodeDetail(
        id=node.id,
        slug=node.slug,
        title=node.title,
        phase=node.phase,
        description=node.description,
        prerequisites=node.prerequisites,
        is_core=node.is_core,
        position_x=node.position_x,
        position_y=node.position_y,
        available_units_count=len(units_brief),
        is_recommended_start=False,
        mastery_status="available",
        units=units_brief,
    )

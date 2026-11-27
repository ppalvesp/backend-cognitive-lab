import calendar as py_calendar
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.security import get_current_user
from app.models.progress import AttemptLog, StudyTimeLog
from app.models.roadmap import LearningUnit
from app.models.user import User
from app.schemas.calendar import (
    CalendarDaySummary,
    ExperienceLevel,
    StudyCalendarResponse,
    StudyCalendarSummary,
    StudyGoalRecommendation,
    StudyRecommendationsBundle,
    StudyTimeLogCreate,
    StudyTimeLogRead,
)

router = APIRouter(prefix="/calendar", tags=["calendar"])

ESTIMATED_MINUTES_PER_ATTEMPT = 8

# Evidence-based spaced-practice targets per experience_level
RECOMMENDED_TARGETS: dict[
    str,
    dict[str, object],
] = {
    "zero": {
        "profile_label": "Partindo do Zero (Fase 0)",
        "daily_hours": 1.0,
        "weekly_hours": 5.0,
        "monthly_hours": 22.0,
        "yearly_hours": 260.0,
        "days_per_week": 5,
        "daily_rationale": "2 blocos curtos de 30 min com foco total evitam sobrecarga cognitiva no início.",
        "weekly_rationale": "5 dias ativos + 2 dias de descanso permitem ao sono consolidar os novos conceitos.",
        "monthly_rationale": "Ritmo sustentável para concluir a Fase 0 e iniciar Fundamentos da Web com retenção real.",
        "yearly_rationale": "260h distribuídas superam maratonas esporádicas e cobrem todo o núcleo de Backend Júnior.",
        "cognitive_tip": "Estudar 1h por dia durante 5 dias retém até 2x mais do que 5h seguidas no domingo (Cepeda et al., 2006).",
    },
    "beginner": {
        "profile_label": "Iniciante em Programação",
        "daily_hours": 1.5,
        "weekly_hours": 7.5,
        "monthly_hours": 32.0,
        "yearly_hours": 390.0,
        "days_per_week": 5,
        "daily_rationale": "60 min de conteúdo novo + 30 min de revisão intercalada FSRS maximizam transferência prática.",
        "weekly_rationale": "5 dias de prática deliberada + pausas estratégicas preservam clareza mental.",
        "monthly_rationale": "32h/mês mantêm constância entre APIs, bancos de dados e exercícios de debug.",
        "yearly_rationale": "390h/ano constroem fluência sólida em Backend, testes, Docker e sistemas em produção.",
        "cognitive_tip": "Intercale 1 bloco de revisão FSRS com 1 bloco de código novo: o esforço de evocação fortalece a memória de longo prazo.",
    },
    "intermediate": {
        "profile_label": "Intermediário em Backend",
        "daily_hours": 2.0,
        "weekly_hours": 10.0,
        "monthly_hours": 43.0,
        "yearly_hours": 520.0,
        "days_per_week": 5,
        "daily_rationale": "2h diárias em blocos profundos cobrem arquitetura, debug real e revisões de alta complexidade.",
        "weekly_rationale": "10h/semana sustentam evolução acelerada sem comprometer a qualidade da retenção.",
        "monthly_rationale": "43h/mês permitem dominar tópicos avançados de escalabilidade, cache, mensageria e segurança.",
        "yearly_rationale": "520h/ano consolidam repertório de nível Pleno/Sênior com base científica e mensurável.",
        "cognitive_tip": "Acima de 2h–3h de estudo intenso por dia, o retorno marginal cai; priorize consistência diária e descanso.",
    },
}


def _compute_intensity(total_minutes: int, daily_goal_minutes: float) -> int:
    if total_minutes <= 0:
        return 0
    ratio = total_minutes / max(1.0, daily_goal_minutes)
    if ratio < 0.35:
        return 1
    if ratio < 0.75:
        return 2
    if ratio < 1.0:
        return 3
    return 4


def _compute_streaks(studied_dates: set[date], today: date) -> tuple[int, int]:
    if not studied_dates:
        return 0, 0

    # Current streak: allow today or yesterday as the active tail
    current = 0
    cursor = today if today in studied_dates else today - timedelta(days=1)
    if cursor in studied_dates:
        while cursor in studied_dates:
            current += 1
            cursor -= timedelta(days=1)

    # Best historical streak
    sorted_dates = sorted(studied_dates)
    best = 1
    run = 1
    for i in range(1, len(sorted_dates)):
        if sorted_dates[i] == sorted_dates[i - 1] + timedelta(days=1):
            run += 1
            best = max(best, run)
        else:
            run = 1

    return current, best


def _pct(actual: float, target: float) -> float:
    if target <= 0:
        return 0.0
    return round(min(200.0, (actual / target) * 100.0), 1)


@router.get(
    "",
    response_model=StudyCalendarResponse,
    summary="Get monthly study calendar, daily hours, streaks, and recommended study targets",
)
async def get_study_calendar(
    year: int | None = Query(default=None, ge=2020, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> StudyCalendarResponse:
    now = datetime.now(UTC)
    today = now.date()
    target_year = year or today.year
    target_month = month or today.month

    # Fetch all study_time_logs and attempt_logs for this user
    time_logs = list(
        (
            await session.execute(
                select(StudyTimeLog)
                .where(StudyTimeLog.user_id == current_user.id)
                .order_by(StudyTimeLog.study_date.asc(), StudyTimeLog.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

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
                .order_by(AttemptLog.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    logs_by_day: dict[date, list[StudyTimeLog]] = {}
    for log in time_logs:
        logs_by_day.setdefault(log.study_date, []).append(log)

    attempts_by_day: dict[date, list[AttemptLog]] = {}
    for att in attempts:
        att_dt = (
            att.created_at
            if att.created_at.tzinfo is not None
            else att.created_at.replace(tzinfo=UTC)
        )
        attempts_by_day.setdefault(att_dt.date(), []).append(att)

    all_active_dates = set(logs_by_day.keys()) | set(attempts_by_day.keys())

    def day_total_minutes(d: date) -> tuple[int, int, int]:
        day_logs = logs_by_day.get(d, [])
        day_attempts = attempts_by_day.get(d, [])
        logged = sum(entry.duration_minutes for entry in day_logs)
        estimated = min(
            180, len(day_attempts) * ESTIMATED_MINUTES_PER_ATTEMPT
        )
        # Never double-count: explicit logs take precedence when larger
        total = max(logged, estimated) if logged > 0 else estimated
        return logged, estimated, total

    # Totals across horizons (today, current week Mon-Sun, viewed/current month, current year)
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)

    today_minutes = day_total_minutes(today)[2]
    week_minutes = 0
    month_minutes = 0
    year_minutes = 0
    days_studied_month = 0
    days_studied_year = 0

    for d in all_active_dates:
        _, _, mins = day_total_minutes(d)
        if mins <= 0:
            continue
        if week_start <= d <= week_end:
            week_minutes += mins
        if d.year == target_year and d.month == target_month:
            month_minutes += mins
            days_studied_month += 1
        if d.year == today.year:
            year_minutes += mins
            days_studied_year += 1

    streak_days, best_streak_days = _compute_streaks(all_active_dates, today)

    # Recommendations based on user's experience_level
    level_key: ExperienceLevel = (
        current_user.experience_level  # type: ignore[assignment]
        if current_user.experience_level in RECOMMENDED_TARGETS
        else "beginner"
    )
    cfg = RECOMMENDED_TARGETS[level_key]
    daily_target = float(cfg["daily_hours"])
    weekly_target = float(cfg["weekly_hours"])
    monthly_target = float(cfg["monthly_hours"])
    yearly_target = float(cfg["yearly_hours"])
    days_per_week = int(cfg["days_per_week"])

    today_hours = round(today_minutes / 60.0, 2)
    week_hours = round(week_minutes / 60.0, 2)
    month_hours = round(month_minutes / 60.0, 2)
    year_hours = round(year_minutes / 60.0, 2)

    # Build every day of the requested month
    _, num_days = py_calendar.monthrange(target_year, target_month)
    daily_goal_minutes = daily_target * 60.0
    month_days: list[CalendarDaySummary] = []

    for day_num in range(1, num_days + 1):
        d = date(target_year, target_month, day_num)
        day_logs = logs_by_day.get(d, [])
        day_attempts = attempts_by_day.get(d, [])
        logged, estimated, total = day_total_minutes(d)

        topics_seen: list[str] = []
        for entry in day_logs:
            if entry.node_slug and entry.node_slug not in topics_seen:
                topics_seen.append(entry.node_slug)
        for att in day_attempts:
            title = att.unit.node.title
            if title not in topics_seen:
                topics_seen.append(title)

        month_days.append(
            CalendarDaySummary(
                date=d,
                logged_minutes=logged,
                estimated_attempt_minutes=estimated,
                total_minutes=total,
                total_hours=round(total / 60.0, 2),
                attempts_count=len(day_attempts),
                sessions_count=len(day_logs),
                topics=topics_seen,
                intensity=_compute_intensity(total, daily_goal_minutes),
                entries=[
                    StudyTimeLogRead(
                        id=entry.id,
                        study_date=entry.study_date,
                        duration_minutes=entry.duration_minutes,
                        source=entry.source,  # type: ignore[arg-type]
                        node_slug=entry.node_slug,
                        notes=entry.notes,
                        created_at=entry.created_at,
                    )
                    for entry in day_logs
                ],
            )
        )

    recommendations = StudyRecommendationsBundle(
        experience_level=level_key,
        profile_label=str(cfg["profile_label"]),
        daily=StudyGoalRecommendation(
            horizon="daily",
            label="Meta Diária",
            recommended_hours=daily_target,
            actual_hours=today_hours,
            progress_pct=_pct(today_hours, daily_target),
            recommended_days_per_week=days_per_week,
            rationale=str(cfg["daily_rationale"]),
        ),
        weekly=StudyGoalRecommendation(
            horizon="weekly",
            label="Meta Semanal",
            recommended_hours=weekly_target,
            actual_hours=week_hours,
            progress_pct=_pct(week_hours, weekly_target),
            recommended_days_per_week=days_per_week,
            rationale=str(cfg["weekly_rationale"]),
        ),
        monthly=StudyGoalRecommendation(
            horizon="monthly",
            label="Meta Mensal",
            recommended_hours=monthly_target,
            actual_hours=month_hours,
            progress_pct=_pct(month_hours, monthly_target),
            rationale=str(cfg["monthly_rationale"]),
        ),
        yearly=StudyGoalRecommendation(
            horizon="yearly",
            label="Meta Anual",
            recommended_hours=yearly_target,
            actual_hours=year_hours,
            progress_pct=_pct(year_hours, yearly_target),
            rationale=str(cfg["yearly_rationale"]),
        ),
        cognitive_tip=str(cfg["cognitive_tip"]),
    )

    return StudyCalendarResponse(
        year=target_year,
        month=target_month,
        today=today,
        summary=StudyCalendarSummary(
            today_hours=today_hours,
            today_minutes=today_minutes,
            week_hours=week_hours,
            month_hours=month_hours,
            year_hours=year_hours,
            streak_days=streak_days,
            best_streak_days=best_streak_days,
            days_studied_month=days_studied_month,
            days_studied_year=days_studied_year,
        ),
        recommendations=recommendations,
        days=month_days,
    )


@router.post(
    "/sessions",
    response_model=StudyTimeLogRead,
    status_code=status.HTTP_201_CREATED,
    summary="Log a study time session for a given day",
)
async def create_study_session_log(
    payload: StudyTimeLogCreate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> StudyTimeLogRead:
    entry = StudyTimeLog(
        user_id=current_user.id,
        study_date=payload.study_date,
        duration_minutes=payload.duration_minutes,
        source=payload.source,
        node_slug=payload.node_slug.strip() if payload.node_slug else None,
        notes=payload.notes.strip() if payload.notes else None,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return StudyTimeLogRead(
        id=entry.id,
        study_date=entry.study_date,
        duration_minutes=entry.duration_minutes,
        source=entry.source,  # type: ignore[arg-type]
        node_slug=entry.node_slug,
        notes=entry.notes,
        created_at=entry.created_at,
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a logged study session owned by the current user",
)
async def delete_study_session_log(
    session_id: UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    entry = (
        await session.execute(
            select(StudyTimeLog).where(
                StudyTimeLog.id == session_id,
                StudyTimeLog.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registro de estudo não encontrado.",
        )
    await session.delete(entry)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

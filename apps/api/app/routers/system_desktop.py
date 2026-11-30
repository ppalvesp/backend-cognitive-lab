from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import (
    get_desktop_appdata_dir,
    save_runtime_overrides,
    settings,
)
from app.core.database import engine, get_db_session
from app.core.security import get_current_user
from app.models.progress import (
    AttemptLog,
    LearnerDoubt,
    StudyTimeLog,
    UserCardState,
)
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.user import User
from app.schemas.system_desktop import (
    BackupAttemptItem,
    BackupCardStateItem,
    BackupImportSummaryResponse,
    BackupStudyTimeItem,
    BackupUserSection,
    PortableBackupPayload,
    RuntimeConfigRead,
    RuntimeConfigUpdateRequest,
)

router = APIRouter(prefix="/system", tags=["system"])


def _mask_secret(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "*" * len(cleaned)
    return f"{cleaned[:6]}...{cleaned[-4:]}"


def _compute_backup_checksum(payload_dict: dict[str, Any]) -> str:
    copy_data = dict(payload_dict)
    copy_data.pop("checksum_sha256", None)
    canonical = json.dumps(
        copy_data, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_sqlite_file_info() -> tuple[str | None, int]:
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None, 0
    db_file = Path(url.database).expanduser().resolve()
    size = db_file.stat().st_size if db_file.exists() else 0
    return str(db_file), size


def _build_runtime_config_read() -> RuntimeConfigRead:
    db_path, db_size = _resolve_sqlite_file_info()
    return RuntimeConfigRead(
        desktop_mode=settings.bcl_desktop_mode,
        database_dialect=engine.dialect.name,
        data_dir=str(get_desktop_appdata_dir()),
        database_path=db_path,
        database_size_bytes=db_size,
        has_openrouter_api_key=bool(settings.openrouter_api_key.strip()),
        openrouter_api_key_masked=_mask_secret(settings.openrouter_api_key),
        openrouter_model=settings.openrouter_model,
        openrouter_base_url=settings.openrouter_base_url,
        ollama_base_url=settings.ollama_base_url,
        ollama_chat_model=settings.ollama_chat_model,
        ollama_embed_model=settings.ollama_embed_model,
        prefer_local_ollama=settings.prefer_local_ollama,
        minimize_to_tray=settings.minimize_to_tray,
    )


@router.get(
    "/runtime-config",
    response_model=RuntimeConfigRead,
    summary="Read active Desktop/AI runtime preferences and local database telemetry",
)
async def get_runtime_config() -> RuntimeConfigRead:
    return _build_runtime_config_read()


@router.patch(
    "/runtime-config",
    response_model=RuntimeConfigRead,
    summary="Persist AI & Desktop settings to %LOCALAPPDATA%\\BackendCognitiveLab\\config.json",
)
async def update_runtime_config(
    payload: RuntimeConfigUpdateRequest,
) -> RuntimeConfigRead:
    updates: dict[str, Any] = {}
    if payload.openrouter_api_key is not None:
        updates["openrouter_api_key"] = payload.openrouter_api_key.strip()
    if payload.openrouter_model is not None and payload.openrouter_model.strip():
        updates["openrouter_model"] = payload.openrouter_model.strip()
    if payload.openrouter_base_url is not None and payload.openrouter_base_url.strip():
        updates["openrouter_base_url"] = payload.openrouter_base_url.strip()
    if payload.ollama_base_url is not None and payload.ollama_base_url.strip():
        updates["ollama_base_url"] = payload.ollama_base_url.strip()
    if payload.ollama_chat_model is not None and payload.ollama_chat_model.strip():
        updates["ollama_chat_model"] = payload.ollama_chat_model.strip()
    if payload.ollama_embed_model is not None and payload.ollama_embed_model.strip():
        updates["ollama_embed_model"] = payload.ollama_embed_model.strip()
    if payload.prefer_local_ollama is not None:
        updates["prefer_local_ollama"] = payload.prefer_local_ollama
    if payload.minimize_to_tray is not None:
        updates["minimize_to_tray"] = payload.minimize_to_tray

    if updates:
        save_runtime_overrides(updates, target=settings)
    return _build_runtime_config_read()


@router.get(
    "/backup/export",
    response_model=PortableBackupPayload,
    summary="Export complete FSRS states, study history, and calendar logs into a portable .bclbackup payload",
)
async def export_learner_backup(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> PortableBackupPayload:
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
    sessions = list(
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

    backup = PortableBackupPayload(
        schema_version=1,
        exported_at=datetime.now(UTC),
        app_version=settings.app_version,
        user=BackupUserSection(
            name=current_user.name,
            experience_level=current_user.experience_level,
            onboarding_completed=current_user.onboarding_completed,
        ),
        card_states=[
            BackupCardStateItem(
                node_slug=c.unit.node.slug,
                unit_type=c.unit.unit_type,
                order_index=c.unit.order_index,
                stability=c.stability,
                difficulty=c.difficulty,
                due_date=c.due_date,
                lapses=c.lapses,
                state=c.state,
                last_reviewed_at=c.last_reviewed_at,
            )
            for c in cards
        ],
        attempt_logs=[
            BackupAttemptItem(
                node_slug=a.unit.node.slug,
                unit_type=a.unit.unit_type,
                order_index=a.unit.order_index,
                user_answer=a.user_answer,
                confidence_level=a.confidence_level,
                is_correct=a.is_correct,
                score=a.score,
                ai_feedback=a.ai_feedback,
                device_type=a.device_type,
                created_at=a.created_at,
            )
            for a in attempts
        ],
        study_time_logs=[
            BackupStudyTimeItem(
                study_date=s.study_date,
                duration_minutes=s.duration_minutes,
                source=s.source,
                node_slug=s.node_slug,
                notes=s.notes,
                created_at=s.created_at,
            )
            for s in sessions
        ],
    )
    raw_dump = backup.model_dump(mode="json")
    backup.checksum_sha256 = _compute_backup_checksum(raw_dump)
    return backup


@router.post(
    "/backup/import",
    response_model=BackupImportSummaryResponse,
    summary="Validate and restore learner FSRS progress, attempts, and study calendar from a .bclbackup payload",
)
async def import_learner_backup(
    payload: PortableBackupPayload,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> BackupImportSummaryResponse:
    if payload.schema_version != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Versão de backup não suportada: {payload.schema_version}.",
        )

    if payload.checksum_sha256:
        expected = _compute_backup_checksum(payload.model_dump(mode="json"))
        if expected != payload.checksum_sha256:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Arquivo de backup corrompido: falha na verificação SHA-256.",
            )

    units_rows = list(
        (
            await session.execute(
                select(LearningUnit)
                .join(RoadmapNode, RoadmapNode.id == LearningUnit.node_id)
                .options(selectinload(LearningUnit.node))
            )
        )
        .scalars()
        .all()
    )
    unit_lookup: dict[tuple[str, str, int], LearningUnit] = {
        (u.node.slug, u.unit_type, u.order_index): u for u in units_rows
    }

    # Replace current learner progress atomically within transaction
    await session.execute(
        delete(AttemptLog).where(AttemptLog.user_id == current_user.id)
    )
    await session.execute(
        delete(UserCardState).where(UserCardState.user_id == current_user.id)
    )
    await session.execute(
        delete(StudyTimeLog).where(StudyTimeLog.user_id == current_user.id)
    )
    await session.execute(
        delete(LearnerDoubt).where(LearnerDoubt.user_id == current_user.id)
    )

    if payload.user.experience_level in ("zero", "beginner", "intermediate"):
        current_user.experience_level = payload.user.experience_level
    current_user.onboarding_completed = payload.user.onboarding_completed
    if payload.user.name.strip():
        current_user.name = payload.user.name.strip()

    restored_cards = 0
    for c_item in payload.card_states:
        unit = unit_lookup.get(
            (c_item.node_slug, c_item.unit_type, c_item.order_index)
        )
        if unit is None:
            continue
        session.add(
            UserCardState(
                user_id=current_user.id,
                unit_id=unit.id,
                stability=c_item.stability,
                difficulty=c_item.difficulty,
                due_date=c_item.due_date,
                lapses=c_item.lapses,
                state=c_item.state,
                last_reviewed_at=c_item.last_reviewed_at,
            )
        )
        restored_cards += 1

    restored_attempts = 0
    for a_item in payload.attempt_logs:
        unit = unit_lookup.get(
            (a_item.node_slug, a_item.unit_type, a_item.order_index)
        )
        if unit is None:
            continue
        session.add(
            AttemptLog(
                user_id=current_user.id,
                unit_id=unit.id,
                user_answer=a_item.user_answer,
                confidence_level=a_item.confidence_level,
                is_correct=a_item.is_correct,
                score=a_item.score,
                ai_feedback=a_item.ai_feedback,
                device_type=a_item.device_type,
                created_at=a_item.created_at,
            )
        )
        restored_attempts += 1

    restored_sessions = 0
    for s_item in payload.study_time_logs:
        session.add(
            StudyTimeLog(
                user_id=current_user.id,
                study_date=s_item.study_date,
                duration_minutes=s_item.duration_minutes,
                source=s_item.source,
                node_slug=s_item.node_slug,
                notes=s_item.notes,
                created_at=s_item.created_at,
            )
        )
        restored_sessions += 1

    await session.commit()
    return BackupImportSummaryResponse(
        restored_card_states=restored_cards,
        restored_attempts=restored_attempts,
        restored_study_sessions=restored_sessions,
        experience_level=current_user.experience_level,
        message=(
            f"Backup restaurado com sucesso ({restored_cards} cartões FSRS, "
            f"{restored_attempts} tentativas e {restored_sessions} sessões no calendário)."
        ),
    )

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class RuntimeConfigRead(BaseModel):
    desktop_mode: bool
    database_dialect: str
    data_dir: str
    database_path: str | None
    database_size_bytes: int
    has_openrouter_api_key: bool
    openrouter_api_key_masked: str
    openrouter_model: str
    openrouter_base_url: str
    ollama_base_url: str
    ollama_chat_model: str
    ollama_embed_model: str
    prefer_local_ollama: bool
    minimize_to_tray: bool


class RuntimeConfigUpdateRequest(BaseModel):
    openrouter_api_key: str | None = Field(
        default=None,
        description="Pass empty string to clear, non-empty string to update, or null to keep unchanged.",
    )
    openrouter_model: str | None = None
    openrouter_base_url: str | None = None
    ollama_base_url: str | None = None
    ollama_chat_model: str | None = None
    ollama_embed_model: str | None = None
    prefer_local_ollama: bool | None = None
    minimize_to_tray: bool | None = None


class BackupUserSection(BaseModel):
    name: str
    experience_level: str
    onboarding_completed: bool


class BackupCardStateItem(BaseModel):
    node_slug: str
    unit_type: str
    order_index: int
    stability: float
    difficulty: float
    due_date: datetime
    lapses: int
    state: str
    last_reviewed_at: datetime | None = None


class BackupAttemptItem(BaseModel):
    node_slug: str
    unit_type: str
    order_index: int
    user_answer: dict[str, Any]
    confidence_level: str
    is_correct: bool
    score: float
    ai_feedback: dict[str, Any] | None = None
    device_type: str = "desktop"
    created_at: datetime


class BackupStudyTimeItem(BaseModel):
    study_date: date
    duration_minutes: int
    source: str = "manual"
    node_slug: str | None = None
    notes: str | None = None
    created_at: datetime


class PortableBackupPayload(BaseModel):
    schema_version: int = 1
    exported_at: datetime
    app_version: str
    checksum_sha256: str = ""
    user: BackupUserSection
    card_states: list[BackupCardStateItem] = Field(default_factory=list)
    attempt_logs: list[BackupAttemptItem] = Field(default_factory=list)
    study_time_logs: list[BackupStudyTimeItem] = Field(default_factory=list)


class BackupImportSummaryResponse(BaseModel):
    restored_card_states: int
    restored_attempts: int
    restored_study_sessions: int
    experience_level: str
    message: str

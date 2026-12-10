import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.roadmap import UnitType
from app.schemas.science import ScienceRefRead
from app.services.ai_grader import (
    AnchorSourceMode,
    ConceptBreakdownItem,
    GraderMode,
    TutorTone,
)
from app.services.fsrs_engine import CalibrationStatus, CardStateName

ConfidenceLevel = Literal["low", "medium", "high"]
DeviceType = Literal["desktop", "mobile"]


class LearningUnitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    node_id: uuid.UUID
    unit_type: UnitType
    order_index: int
    content_json: dict[str, Any]
    rubric_json: dict[str, Any]
    science_ref: ScienceRefRead | None = None


class NodeStudyCycleResponse(BaseModel):
    node_id: uuid.UUID
    slug: str
    title: str
    phase: int
    description: str
    pretest_completed: bool
    total_units: int
    units: list[LearningUnitRead]


class AttemptSubmissionRequest(BaseModel):
    user_answer: dict[str, Any] = Field(
        description="Structured user answer payload matching the unit type."
    )
    confidence_level: ConfidenceLevel = "medium"
    device_type: DeviceType = "desktop"


class AttemptSubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_id: uuid.UUID
    unit_id: uuid.UUID
    unit_type: UnitType
    is_correct: bool
    score: float
    confidence_level: ConfidenceLevel
    calibration_alert: str | None = None
    fsrs_state: CardStateName
    due_date: datetime
    feedback: dict[str, Any]
    created_at: datetime


class EvaluateSummaryRequest(BaseModel):
    unit_id: uuid.UUID | None = Field(
        default=None, description="UUID of the blind_summary learning unit."
    )
    node_slug: str | None = Field(
        default=None,
        description="Optional roadmap node slug if unit_id is omitted.",
    )
    summary_text: str = Field(
        min_length=5,
        max_length=6000,
        description="Learner's blind self-explanation written from memory.",
    )
    confidence_level: ConfidenceLevel = "medium"
    device_type: DeviceType = "desktop"

    @model_validator(mode="after")
    def ensure_target_identifier(self) -> "EvaluateSummaryRequest":
        if self.unit_id is None and not (
            self.node_slug and self.node_slug.strip()
        ):
            raise ValueError("Either 'unit_id' or 'node_slug' must be provided.")
        return self


class EvaluateSummaryResponse(BaseModel):
    attempt_id: uuid.UUID
    unit_id: uuid.UUID
    node_slug: str
    score: float
    passed: bool
    grader_mode: GraderMode
    model_used: str
    tutor_tone: TutorTone
    concept_breakdown: list[ConceptBreakdownItem]
    conceptual_gaps: list[str]
    detected_misconceptions: list[str]
    elaborative_follow_up: str
    calibration_status: CalibrationStatus
    illusion_of_competence: bool
    fsrs_due_date: datetime
    science_ref: ScienceRefRead | None = None
    mcp_tools_used: list[str] = Field(default_factory=list)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)


class PretestAnchorRequest(BaseModel):
    unit_id: uuid.UUID
    question_id: str = Field(min_length=1, max_length=64)
    question_prompt: str | None = Field(default=None, max_length=600)


class PretestAnchorResponse(BaseModel):
    unit_id: uuid.UUID
    question_id: str
    analogy: str
    guiding_question: str
    source_mode: AnchorSourceMode
    model_used: str


class PretestGenerateRequest(BaseModel):
    unit_id: uuid.UUID
    avoid_prompts: list[str] = Field(default_factory=list, max_length=10)


class PretestOptionPublic(BaseModel):
    id: str
    text: str


class PretestQuestionPublic(BaseModel):
    id: str
    prompt: str
    options: list[PretestOptionPublic]


class PretestGenerateResponse(BaseModel):
    unit_id: uuid.UUID
    provider: Literal["ollama_local", "openrouter_rag", "shuffled_seed_fallback"]
    model_used: str
    mcp_tools_used: list[str]
    variant_token: str
    questions: list[PretestQuestionPublic]


class SandboxAssertionItem(BaseModel):
    label: str
    passed: bool


class RunPythonSandboxRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4000)
    unit_id: uuid.UUID | None = None


class RunPythonSandboxResponse(BaseModel):
    ok: bool
    stdout: str
    error: str | None = None
    state_preview: list[str] = Field(default_factory=list)
    assertions: list[SandboxAssertionItem] = Field(default_factory=list)
    equivalence_passed: bool = False
    duration_ms: float


class RunSqlSandboxRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=4000)


class RunSqlSandboxResponse(BaseModel):
    ok: bool
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    rows_affected: int = 0
    statements_executed: int = 0
    summary: str = ""
    error: str | None = None
    duration_ms: float

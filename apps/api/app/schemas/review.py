import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.roadmap import UnitType
from app.schemas.science import ScienceRefRead
from app.schemas.study import ConfidenceLevel, DeviceType
from app.services.ai_grader import ConceptBreakdownItem, GraderMode, TutorTone
from app.services.fsrs_engine import CalibrationStatus, CardStateName, FSRSRating

PriorityReason = Literal["illusion_of_competence", "overdue", "ahead", "new"]


class ReviewQueueItem(BaseModel):
    card_state_id: uuid.UUID | None = None
    unit_id: uuid.UUID
    node_id: uuid.UUID
    node_slug: str
    node_title: str
    phase: int
    unit_type: UnitType
    content_json: dict[str, Any]
    rubric_json: dict[str, Any]
    state: CardStateName
    stability: float
    difficulty: float
    retrievability: float
    due_date: datetime
    lapses: int
    priority_reason: PriorityReason
    urgency_score: float
    active_question_id: str | None = None
    unit_science_tip: ScienceRefRead | None = None


class ReviewQueueResponse(BaseModel):
    generated_at: datetime
    total_due: int
    total_studied_cards: int = 0
    returned_count: int
    distinct_nodes_count: int
    is_interleaved: bool
    illusion_alerts_count: int
    science_tip: ScienceRefRead | None = None
    items: list[ReviewQueueItem]


class ReviewGradeRequest(BaseModel):
    unit_id: uuid.UUID
    rating: FSRSRating = Field(
        description="FSRS recall rating: 1=Again (Errei), 2=Hard (Difícil), 3=Good (Bom), 4=Easy (Fácil)."
    )
    confidence_level: ConfidenceLevel = Field(
        description="Metacognitive confidence selected BEFORE revealing the answer."
    )
    user_answer: dict[str, Any] = Field(default_factory=dict)
    device_type: DeviceType = "mobile"


class CalibrationFeedbackSchema(BaseModel):
    status: CalibrationStatus
    illusion_of_competence: bool
    priority_boosted: bool
    confidence_level: ConfidenceLevel
    is_correct: bool
    message: str
    science_tip: ScienceRefRead | None = None


class ReviewGradeResponse(BaseModel):
    attempt_id: uuid.UUID
    card_state_id: uuid.UUID
    unit_id: uuid.UUID
    node_slug: str
    rating: FSRSRating
    state: CardStateName
    stability: float
    difficulty: float
    retrievability_before: float
    interval_days: float
    due_date: datetime
    lapses: int
    last_reviewed_at: datetime
    calibration: CalibrationFeedbackSchema


class ReviewEvaluateObjectiveRequest(BaseModel):
    unit_id: uuid.UUID
    confidence_level: ConfidenceLevel = "medium"
    device_type: DeviceType = "desktop"
    question_id: str | None = None
    selected_option_id: str | None = None
    blanks: dict[str, str] = Field(default_factory=dict)


class ReviewEvaluateObjectiveResponse(BaseModel):
    unit_id: uuid.UUID
    unit_type: UnitType
    node_slug: str
    is_correct: bool
    score: float = Field(ge=0.0, le=1.0)
    feedback: dict[str, Any]
    grade: ReviewGradeResponse


class ReviewEvaluateAnswerRequest(BaseModel):
    unit_id: uuid.UUID
    user_answer_text: str = Field(min_length=3, max_length=4000)
    confidence_level: ConfidenceLevel = "medium"
    device_type: DeviceType = "desktop"


class ReviewEvaluateAnswerResponse(BaseModel):
    unit_id: uuid.UUID
    node_slug: str
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    grader_mode: GraderMode
    model_used: str
    tutor_tone: TutorTone = "standard_technical"
    concept_breakdown: list[ConceptBreakdownItem]
    conceptual_gaps: list[str]
    detected_misconceptions: list[str]
    elaborative_follow_up: str
    mcp_tools_used: list[str] = Field(default_factory=list)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)
    grade: ReviewGradeResponse

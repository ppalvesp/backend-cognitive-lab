import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.roadmap import UnitType
from app.schemas.study import ConfidenceLevel, DeviceType
from app.services.fsrs_engine import CardStateName


class PhaseProgressItem(BaseModel):
    phase: int
    title: str
    total_nodes: int
    started_nodes: int
    mastered_nodes: int
    completion_pct: float


class RetentionCurvePoint(BaseModel):
    day_offset: int
    label: str
    estimated_retention_pct: float


class CoolingCardItem(BaseModel):
    unit_id: uuid.UUID
    node_slug: str
    node_title: str
    phase: int
    unit_type: UnitType
    state: CardStateName
    stability: float
    difficulty: float
    retrievability_pct: float
    due_date: datetime
    is_overdue: bool


class ConfidenceTierMetric(BaseModel):
    confidence_level: ConfidenceLevel
    attempts: int
    accuracy_pct: float
    expected_pct: float


class CalibrationSummary(BaseModel):
    calibration_index: float
    total_attempts: int
    overall_accuracy_pct: float
    illusion_of_competence_count: int
    underconfident_count: int
    tiers: list[ConfidenceTierMetric]


class StudyHistoryItem(BaseModel):
    attempt_id: uuid.UUID
    node_slug: str
    node_title: str
    unit_type: UnitType
    score: float
    is_correct: bool
    confidence_level: ConfidenceLevel
    illusion_of_competence: bool
    device_type: DeviceType
    created_at: datetime


class RetentionDashboardResponse(BaseModel):
    generated_at: datetime
    active_cards_count: int
    due_now_count: int
    average_retrievability_pct: float
    phase_progress: list[PhaseProgressItem]
    retention_curve: list[RetentionCurvePoint]
    cooling_cards: list[CoolingCardItem]
    calibration: CalibrationSummary
    recent_history: list[StudyHistoryItem]

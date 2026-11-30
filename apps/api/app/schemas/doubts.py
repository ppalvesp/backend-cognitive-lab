import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DoubtStatus = Literal["open", "resolved"]
DoubtSource = Literal[
    "mistake",
    "conceptual_gap",
    "misconception",
    "tutor_question",
    "anchor_request",
    "manual",
]


class LearnerDoubtRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    node_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    phase: int
    phase_title: str
    node_slug: str
    node_title: str
    unit_type: str
    exercise_label: str
    source: DoubtSource
    concept_label: str
    detail: str
    user_excerpt: str | None
    personal_note: str | None
    occurrences: int
    status: DoubtStatus
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None


class PhaseDoubtSummary(BaseModel):
    phase: int
    phase_title: str
    open_count: int
    resolved_count: int


class WeakestSubphaseSummary(BaseModel):
    node_slug: str
    node_title: str
    phase: int
    phase_title: str
    open_count: int
    total_occurrences: int


class DoubtListResponse(BaseModel):
    total_open: int
    total_resolved: int
    recurrent_count: int
    weakest_subphase: WeakestSubphaseSummary | None
    by_phase: list[PhaseDoubtSummary]
    top_weaknesses: list[LearnerDoubtRead]
    items: list[LearnerDoubtRead]


class CreateManualDoubtRequest(BaseModel):
    node_slug: str = Field(min_length=1, max_length=120)
    unit_type: str = Field(default="worked_example", max_length=32)
    concept_label: str = Field(min_length=2, max_length=220)
    detail: str = Field(min_length=2, max_length=2000)
    personal_note: str | None = Field(default=None, max_length=2000)


class UpdateLearnerDoubtRequest(BaseModel):
    status: DoubtStatus | None = None
    personal_note: str | None = Field(default=None, max_length=2000)

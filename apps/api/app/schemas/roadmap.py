import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UnitType = Literal[
    "pretest",
    "worked_example",
    "faded_example",
    "blind_summary",
    "debug_challenge",
]


class RoadmapEdge(BaseModel):
    id: str
    source: str = Field(description="Prerequisite node slug")
    target: str = Field(description="Dependent node slug")


class PhaseSummary(BaseModel):
    phase: int
    title: str
    total_nodes: int
    seeded_nodes: int


class RoadmapNodeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    phase: int
    description: str
    prerequisites: list[str]
    is_core: bool
    position_x: float
    position_y: float
    available_units_count: int = 0
    is_recommended_start: bool = False
    mastery_status: Literal["locked", "available", "in_progress", "mastered"] = (
        "available"
    )


class LearningUnitBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    unit_type: UnitType
    order_index: int


class RoadmapNodeDetail(RoadmapNodeSummary):
    units: list[LearningUnitBrief]


class RoadmapGraphResponse(BaseModel):
    total_nodes: int
    total_seeded_units: int
    recommended_phase: int = 1
    recommended_start_slug: str = "internet-basics"
    phase_0_unlocked: bool = False
    phases: list[PhaseSummary]
    nodes: list[RoadmapNodeSummary]
    edges: list[RoadmapEdge]

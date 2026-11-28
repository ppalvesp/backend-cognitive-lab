import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.db_types import PortableJSON

if TYPE_CHECKING:
    from app.models.progress import AttemptLog, UserCardState


class RoadmapNode(Base):
    __tablename__ = "roadmap_nodes"
    __table_args__ = (
        CheckConstraint("phase >= 0 AND phase <= 5", name="phase_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slug: Mapped[str] = mapped_column(
        String(100), unique=True, index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    phase: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    prerequisites: Mapped[list[str]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    is_core: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    position_x: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    position_y: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    learning_units: Mapped[list["LearningUnit"]] = relationship(
        back_populates="node",
        cascade="all, delete-orphan",
        order_by="LearningUnit.order_index",
    )


class LearningUnit(Base):
    __tablename__ = "learning_units"
    __table_args__ = (
        CheckConstraint(
            "unit_type IN ('pretest', 'worked_example', 'faded_example', 'blind_summary', 'debug_challenge')",
            name="valid_unit_type",
        ),
        UniqueConstraint(
            "node_id",
            "unit_type",
            "order_index",
            name="uq_learning_units_node_type_order",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("roadmap_nodes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    unit_type: Mapped[str] = mapped_column(String(32), nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, nullable=False
    )
    rubric_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, nullable=False, default=dict
    )

    node: Mapped["RoadmapNode"] = relationship(back_populates="learning_units")
    card_states: Mapped[list["UserCardState"]] = relationship(
        back_populates="unit", cascade="all, delete-orphan"
    )
    attempt_logs: Mapped[list["AttemptLog"]] = relationship(
        back_populates="unit", cascade="all, delete-orphan"
    )

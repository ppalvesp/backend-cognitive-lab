import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.roadmap import LearningUnit
    from app.models.user import User


class UserCardState(Base):
    __tablename__ = "user_card_states"
    __table_args__ = (
        CheckConstraint(
            "state IN ('new', 'learning', 'review', 'relearning')",
            name="valid_card_state",
        ),
        UniqueConstraint(
            "user_id", "unit_id", name="uq_user_card_states_user_unit"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("learning_units.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    stability: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    difficulty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    due_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="new"
    )
    last_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="card_states")
    unit: Mapped["LearningUnit"] = relationship(back_populates="card_states")


class AttemptLog(Base):
    __tablename__ = "attempt_logs"
    __table_args__ = (
        CheckConstraint(
            "confidence_level IN ('low', 'medium', 'high')",
            name="valid_confidence_level",
        ),
        CheckConstraint(
            "device_type IN ('desktop', 'mobile')",
            name="valid_device_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("learning_units.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_answer: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    confidence_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium"
    )
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ai_feedback: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    device_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="desktop"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="attempt_logs")
    unit: Mapped["LearningUnit"] = relationship(back_populates="attempt_logs")


class StudyTimeLog(Base):
    __tablename__ = "study_time_logs"
    __table_args__ = (
        CheckConstraint(
            "duration_minutes >= 1 AND duration_minutes <= 720",
            name="valid_duration_minutes",
        ),
        CheckConstraint(
            "source IN ('manual', 'timer', 'auto_attempt')",
            name="valid_study_time_source",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    study_date: Mapped[date] = mapped_column(
        Date, index=True, nullable=False
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="manual"
    )
    node_slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(280), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="study_time_logs")

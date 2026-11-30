import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, String, Uuid, false, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.db_types import UTCDateTime

if TYPE_CHECKING:
    from app.models.progress import (
        AttemptLog,
        LearnerDoubt,
        StudyTimeLog,
        UserCardState,
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "experience_level IN ('zero', 'beginner', 'intermediate')",
            name="valid_experience_level",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    experience_level: Mapped[str] = mapped_column(
        String(20),
        server_default=text("'beginner'"),
        default="beginner",
        nullable=False,
    )
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean,
        server_default=false(),
        default=False,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )

    card_states: Mapped[list["UserCardState"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    attempt_logs: Mapped[list["AttemptLog"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    study_time_logs: Mapped[list["StudyTimeLog"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    learner_doubts: Mapped[list["LearnerDoubt"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

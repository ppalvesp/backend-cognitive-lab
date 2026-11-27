"""Add study_time_logs table for study calendar tracking.

Revision ID: 0004_study_calendar
Revises: 0003_zero_starting_point
Create Date: 2026-11-27 11:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_study_calendar"
down_revision: str | None = "0003_zero_starting_point"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "study_time_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("study_date", sa.Date(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "source",
            sa.String(length=24),
            server_default=sa.text("'manual'"),
            nullable=False,
        ),
        sa.Column("node_slug", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.String(length=280), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "duration_minutes >= 1 AND duration_minutes <= 720",
            name=op.f("ck_study_time_logs_valid_duration_minutes"),
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'timer', 'auto_attempt')",
            name=op.f("ck_study_time_logs_valid_study_time_source"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_study_time_logs_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_time_logs")),
    )
    op.create_index(
        op.f("ix_study_time_logs_user_id"),
        "study_time_logs",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_time_logs_study_date"),
        "study_time_logs",
        ["study_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_time_logs_created_at"),
        "study_time_logs",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_study_time_logs_created_at"), table_name="study_time_logs"
    )
    op.drop_index(
        op.f("ix_study_time_logs_study_date"), table_name="study_time_logs"
    )
    op.drop_index(
        op.f("ix_study_time_logs_user_id"), table_name="study_time_logs"
    )
    op.drop_table("study_time_logs")

"""Create core relational and pgvector tables for Milestone 1.

Revision ID: 0002_core_schema
Revises: 0001_enable_pgvector
Create Date: 2026-11-25 05:14:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0002_core_schema"
down_revision: str | None = "0001_enable_pgvector"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "roadmap_nodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("phase", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "prerequisites",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("is_core", sa.Boolean(), nullable=False),
        sa.Column("position_x", sa.Float(), nullable=False),
        sa.Column("position_y", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "phase >= 1 AND phase <= 5",
            name=op.f("ck_roadmap_nodes_phase_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roadmap_nodes")),
    )
    op.create_index(
        op.f("ix_roadmap_nodes_phase"), "roadmap_nodes", ["phase"], unique=False
    )
    op.create_index(
        op.f("ix_roadmap_nodes_slug"), "roadmap_nodes", ["slug"], unique=True
    )

    op.create_table(
        "science_refs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("authors", sa.String(length=200), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("principle_tag", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("ui_tip", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_science_refs")),
    )
    op.create_index(
        op.f("ix_science_refs_principle_tag"),
        "science_refs",
        ["principle_tag"],
        unique=True,
    )

    op.create_table(
        "learning_units",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("node_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_type", sa.String(length=32), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column(
            "content_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "rubric_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.CheckConstraint(
            "unit_type IN ('pretest', 'worked_example', 'faded_example', 'blind_summary', 'debug_challenge')",
            name=op.f("ck_learning_units_valid_unit_type"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id"],
            ["roadmap_nodes.id"],
            name=op.f("fk_learning_units_node_id_roadmap_nodes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_units")),
        sa.UniqueConstraint(
            "node_id",
            "unit_type",
            "order_index",
            name="uq_learning_units_node_type_order",
        ),
    )
    op.create_index(
        op.f("ix_learning_units_node_id"),
        "learning_units",
        ["node_id"],
        unique=False,
    )

    op.create_table(
        "user_card_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stability", sa.Float(), nullable=False),
        sa.Column("difficulty", sa.Float(), nullable=False),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column(
            "last_reviewed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.CheckConstraint(
            "state IN ('new', 'learning', 'review', 'relearning')",
            name=op.f("ck_user_card_states_valid_card_state"),
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["learning_units.id"],
            name=op.f("fk_user_card_states_unit_id_learning_units"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_card_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_card_states")),
        sa.UniqueConstraint(
            "user_id", "unit_id", name="uq_user_card_states_user_unit"
        ),
    )
    op.create_index(
        op.f("ix_user_card_states_due_date"),
        "user_card_states",
        ["due_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_card_states_unit_id"),
        "user_card_states",
        ["unit_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_card_states_user_id"),
        "user_card_states",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "attempt_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "user_answer",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("confidence_level", sa.String(length=16), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column(
            "ai_feedback",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("device_type", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence_level IN ('low', 'medium', 'high')",
            name=op.f("ck_attempt_logs_valid_confidence_level"),
        ),
        sa.CheckConstraint(
            "device_type IN ('desktop', 'mobile')",
            name=op.f("ck_attempt_logs_valid_device_type"),
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["learning_units.id"],
            name=op.f("fk_attempt_logs_unit_id_learning_units"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_attempt_logs_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attempt_logs")),
    )
    op.create_index(
        op.f("ix_attempt_logs_created_at"),
        "attempt_logs",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attempt_logs_unit_id"),
        "attempt_logs",
        ["unit_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attempt_logs_user_id"),
        "attempt_logs",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_attempt_logs_user_id"), table_name="attempt_logs")
    op.drop_index(op.f("ix_attempt_logs_unit_id"), table_name="attempt_logs")
    op.drop_index(op.f("ix_attempt_logs_created_at"), table_name="attempt_logs")
    op.drop_table("attempt_logs")

    op.drop_index(
        op.f("ix_user_card_states_user_id"), table_name="user_card_states"
    )
    op.drop_index(
        op.f("ix_user_card_states_unit_id"), table_name="user_card_states"
    )
    op.drop_index(
        op.f("ix_user_card_states_due_date"), table_name="user_card_states"
    )
    op.drop_table("user_card_states")

    op.drop_index(
        op.f("ix_learning_units_node_id"), table_name="learning_units"
    )
    op.drop_table("learning_units")

    op.drop_index(
        op.f("ix_science_refs_principle_tag"), table_name="science_refs"
    )
    op.drop_table("science_refs")

    op.drop_index(op.f("ix_roadmap_nodes_slug"), table_name="roadmap_nodes")
    op.drop_index(op.f("ix_roadmap_nodes_phase"), table_name="roadmap_nodes")
    op.drop_table("roadmap_nodes")

    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")

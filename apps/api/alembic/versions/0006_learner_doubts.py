"""Add learner_doubts table for tracking weaknesses and doubts across phases and exercises.

Revision ID: 0006_learner_doubts
Revises: 0005_rag_doc_chunks
Create Date: 2026-11-30 15:40:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_learner_doubts"
down_revision: str | None = "0005_rag_doc_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "learner_doubts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("node_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("unit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("dedup_key", sa.String(length=220), nullable=False),
        sa.Column(
            "phase",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("phase_title", sa.String(length=180), nullable=False),
        sa.Column("node_slug", sa.String(length=120), nullable=False),
        sa.Column("node_title", sa.String(length=180), nullable=False),
        sa.Column("unit_type", sa.String(length=32), nullable=False),
        sa.Column("exercise_label", sa.String(length=220), nullable=False),
        sa.Column(
            "source",
            sa.String(length=32),
            server_default=sa.text("'mistake'"),
            nullable=False,
        ),
        sa.Column("concept_label", sa.String(length=220), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("user_excerpt", sa.Text(), nullable=True),
        sa.Column("personal_note", sa.Text(), nullable=True),
        sa.Column(
            "occurrences",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'resolved')",
            name=op.f("ck_learner_doubts_valid_doubt_status"),
        ),
        sa.CheckConstraint(
            "source IN ('mistake', 'conceptual_gap', 'misconception', 'tutor_question', 'anchor_request', 'manual')",
            name=op.f("ck_learner_doubts_valid_doubt_source"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_learner_doubts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"],
            ["roadmap_nodes.id"],
            name=op.f("fk_learner_doubts_node_id_roadmap_nodes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["learning_units.id"],
            name=op.f("fk_learner_doubts_unit_id_learning_units"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learner_doubts")),
        sa.UniqueConstraint(
            "user_id",
            "dedup_key",
            name="uq_learner_doubts_user_dedup",
        ),
    )
    op.create_index(
        op.f("ix_learner_doubts_user_id"),
        "learner_doubts",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_node_id"),
        "learner_doubts",
        ["node_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_unit_id"),
        "learner_doubts",
        ["unit_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_phase"),
        "learner_doubts",
        ["phase"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_node_slug"),
        "learner_doubts",
        ["node_slug"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_status"),
        "learner_doubts",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_learner_doubts_last_seen_at"),
        "learner_doubts",
        ["last_seen_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_learner_doubts_last_seen_at"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_status"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_node_slug"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_phase"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_unit_id"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_node_id"), table_name="learner_doubts"
    )
    op.drop_index(
        op.f("ix_learner_doubts_user_id"), table_name="learner_doubts"
    )
    op.drop_table("learner_doubts")

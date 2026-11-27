"""Add User experience_level/onboarding_completed and enable Phase 0 in roadmap_nodes.

Revision ID: 0003_zero_starting_point
Revises: 0002_core_schema
Create Date: 2026-11-25 11:58:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_zero_starting_point"
down_revision: str | None = "0002_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "experience_level",
            sa.String(length=20),
            server_default=sa.text("'beginner'"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "onboarding_completed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_users_valid_experience_level"),
        "users",
        "experience_level IN ('zero', 'beginner', 'intermediate')",
    )

    op.drop_constraint(
        op.f("ck_roadmap_nodes_phase_range"),
        "roadmap_nodes",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_roadmap_nodes_phase_range"),
        "roadmap_nodes",
        "phase >= 0 AND phase <= 5",
    )


def downgrade() -> None:
    op.execute("DELETE FROM roadmap_nodes WHERE phase = 0")
    op.drop_constraint(
        op.f("ck_roadmap_nodes_phase_range"),
        "roadmap_nodes",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_roadmap_nodes_phase_range"),
        "roadmap_nodes",
        "phase >= 1 AND phase <= 5",
    )

    op.drop_constraint(
        op.f("ck_users_valid_experience_level"),
        "users",
        type_="check",
    )
    op.drop_column("users", "onboarding_completed")
    op.drop_column("users", "experience_level")

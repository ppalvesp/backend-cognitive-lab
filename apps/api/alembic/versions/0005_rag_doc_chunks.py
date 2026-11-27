"""Add official_doc_chunks table with pgvector HNSW cosine index for RAG tutor.

Revision ID: 0005_rag_doc_chunks
Revises: 0004_study_calendar
Create Date: 2026-11-27 11:15:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0005_rag_doc_chunks"
down_revision: str | None = "0004_study_calendar"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "official_doc_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("stack", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("source_name", sa.String(length=160), nullable=False),
        sa.Column("source_url", sa.String(length=320), nullable=False),
        sa.Column(
            "min_phase",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("symbols", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("keywords", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "embedding_model",
            sa.String(length=64),
            server_default=sa.text("'local-trigram-1024'"),
            nullable=False,
        ),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_official_doc_chunks")),
    )
    op.create_index(
        op.f("ix_official_doc_chunks_slug"),
        "official_doc_chunks",
        ["slug"],
        unique=True,
    )
    op.create_index(
        op.f("ix_official_doc_chunks_stack"),
        "official_doc_chunks",
        ["stack"],
        unique=False,
    )
    op.execute(
        "CREATE INDEX ix_official_doc_chunks_embedding_hnsw "
        "ON official_doc_chunks USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_official_doc_chunks_embedding_hnsw")
    op.drop_index(
        op.f("ix_official_doc_chunks_stack"),
        table_name="official_doc_chunks",
    )
    op.drop_index(
        op.f("ix_official_doc_chunks_slug"),
        table_name="official_doc_chunks",
    )
    op.drop_table("official_doc_chunks")

import uuid
from datetime import datetime

from sqlalchemy import Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.db_types import PortableJSON, PortableVector, UTCDateTime

EMBEDDING_DIM = 1024


class OfficialDocChunk(Base):
    __tablename__ = "official_doc_chunks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slug: Mapped[str] = mapped_column(
        String(120), unique=True, index=True, nullable=False
    )
    stack: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_url: Mapped[str] = mapped_column(String(320), nullable=False)
    min_phase: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    symbols: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    keywords: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[str] = mapped_column(
        String(64), default="local-trigram-1024", nullable=False
    )
    embedding: Mapped[list[float]] = mapped_column(
        PortableVector(EMBEDDING_DIM), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

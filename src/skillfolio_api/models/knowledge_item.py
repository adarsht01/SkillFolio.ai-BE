"""Structured knowledge values and their searchable embeddings."""

from datetime import datetime
from typing import Any, TYPE_CHECKING
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from skillfolio_api.db.base import Base
from skillfolio_api.models.knowledge_enums import KnowledgeCardinality

if TYPE_CHECKING:
    from skillfolio_api.models.knowledge_source import KnowledgeSource


class KnowledgeItem(Base):
    """A structured value extracted from or entered under a knowledge source."""

    __tablename__ = "knowledge_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "type", "cardinality"],
            [
                "knowledge_types.user_id",
                "knowledge_types.type",
                "knowledge_types.cardinality",
            ],
            ondelete="CASCADE",
            name="fk_knowledge_items_user_type_cardinality",
        ),
        ForeignKeyConstraint(
            ["source_id", "user_id"],
            ["knowledge_sources.id", "knowledge_sources.user_id"],
            ondelete="CASCADE",
            name="fk_knowledge_items_source_user",
        ),
        Index("ix_knowledge_items_user_id", "user_id"),
        Index("ix_knowledge_items_source_id", "source_id"),
        Index("ix_knowledge_items_user_active", "user_id", "is_active"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(100), nullable=False)
    cardinality: Mapped[KnowledgeCardinality] = mapped_column(
        SqlEnum(
            KnowledgeCardinality,
            name="knowledge_cardinality",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    data: Mapped[Any] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    labels: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list, server_default=text("'{}'")
    )
    is_active: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    source: Mapped["KnowledgeSource"] = relationship(
        back_populates="items", foreign_keys=[source_id, user_id]
    )

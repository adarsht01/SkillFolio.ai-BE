"""User-defined categories for structured knowledge items."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from skillfolio_api.db.base import Base
from skillfolio_api.models.knowledge_enums import KnowledgeCardinality


class KnowledgeType(Base):
    """A user-defined type and its expected value cardinality."""

    __tablename__ = "knowledge_types"
    __table_args__ = (
        UniqueConstraint("user_id", "type", name="uq_knowledge_types_user_type"),
        UniqueConstraint(
            "user_id", "type", "cardinality", name="uq_knowledge_types_user_type_cardinality"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    cardinality: Mapped[KnowledgeCardinality] = mapped_column(
        SqlEnum(
            KnowledgeCardinality,
            name="knowledge_cardinality",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

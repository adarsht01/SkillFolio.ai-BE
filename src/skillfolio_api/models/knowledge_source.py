"""Uploaded files and manually entered text owned by a user."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from skillfolio_api.db.base import Base
from skillfolio_api.models.knowledge_enums import KnowledgeSourceStatus, KnowledgeSourceType

if TYPE_CHECKING:
    from skillfolio_api.models.knowledge_item import KnowledgeItem
    from skillfolio_api.models.user import User


def _enum_values(enum_class: type[KnowledgeSourceType] | type[KnowledgeSourceStatus]) -> list[str]:
    """Persist enum values rather than Python enum member names."""
    return [member.value for member in enum_class]


class KnowledgeSource(Base):
    """A file or manually entered text that provides knowledge items."""

    __tablename__ = "knowledge_sources"
    __table_args__ = (
        Index("ix_knowledge_sources_user_id", "user_id"),
        UniqueConstraint("id", "user_id", name="uq_knowledge_sources_id_user"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_type: Mapped[KnowledgeSourceType] = mapped_column(
        SqlEnum(
            KnowledgeSourceType,
            name="knowledge_source_type",
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    file_name: Mapped[str | None] = mapped_column(String(255))
    s3_object_key: Mapped[str | None] = mapped_column(String(1024))
    bucket_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[KnowledgeSourceStatus] = mapped_column(
        SqlEnum(
            KnowledgeSourceStatus,
            name="knowledge_source_status",
            values_callable=_enum_values,
        ),
        nullable=False,
        default=KnowledgeSourceStatus.UPLOADED,
        server_default=KnowledgeSourceStatus.UPLOADED.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    raw_text: Mapped[str | None] = mapped_column(Text)
    processing_error: Mapped[str | None] = mapped_column(Text)

    user: Mapped["User"] = relationship(back_populates="knowledge_sources")
    items: Mapped[list["KnowledgeItem"]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[KnowledgeItem.source_id, KnowledgeItem.user_id]",
    )

    @property
    def additional_information(self) -> str | None:
        """Return manually entered text for authenticated source management responses."""
        if self.source_type == KnowledgeSourceType.MANUAL:
            return self.raw_text
        return None

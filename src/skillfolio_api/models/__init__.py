"""SQLAlchemy models; importing them registers tables with Alembic metadata."""

from skillfolio_api.models.knowledge_source import KnowledgeSource
from skillfolio_api.models.knowledge_item import KnowledgeItem
from skillfolio_api.models.knowledge_type import KnowledgeType
from skillfolio_api.models.llm_credential import LlmCredential
from skillfolio_api.models.user import User

__all__ = ["KnowledgeItem", "KnowledgeSource", "KnowledgeType", "LlmCredential", "User"]

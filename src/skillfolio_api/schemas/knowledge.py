"""Request and response schemas for document-backed knowledge sources."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from skillfolio_api.models.knowledge_enums import KnowledgeCardinality, KnowledgeSourceStatus
from skillfolio_api.schemas.validators import USERNAME_PATTERN, validate_user_name


class KnowledgeSourceResponse(BaseModel):
    """Safe source status returned after upload and during processing."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_type: str
    file_name: str | None
    additional_information: str | None = None
    status: KnowledgeSourceStatus
    created_at: datetime
    is_active: bool
    processing_error: str | None = None


class KnowledgeSourceActiveUpdate(BaseModel):
    """Request to activate or deactivate one knowledge source."""

    is_active: bool


class KnowledgeQueryRequest(BaseModel):
    """A public natural-language query about a candidate's knowledge."""

    user_name: str = Field(min_length=4, max_length=64, pattern=USERNAME_PATTERN)
    query: str = Field(min_length=1, max_length=4000)

    @field_validator("user_name")
    @classmethod
    def normalize_user_name(cls, value: str) -> str:
        return validate_user_name(value)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("The query cannot be blank")
        return value


class KnowledgeQueryResponse(BaseModel):
    """Grounded answer and routing outcome for a knowledge query."""

    status: Literal["answered", "conversation", "out_of_scope", "no_information"]
    answer: str
    matched_types: list[str] = Field(default_factory=list)


class KnowledgeDataField(BaseModel):
    """One arbitrary JSON property represented in a strict fixed schema."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=255)
    value_json: str


class ExtractedKnowledgeItem(BaseModel):
    """One structured knowledge value emitted by the extraction model."""

    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=100)
    type_description: str | None = Field(default=None, max_length=2000)
    cardinality: KnowledgeCardinality
    title: str = Field(min_length=1, max_length=255)
    data: list[KnowledgeDataField]
    labels: list[str] = Field(default_factory=list)


class KnowledgeExtraction(BaseModel):
    """Strict structured response used by the LLM extraction node."""

    model_config = ConfigDict(extra="forbid")

    items: list[ExtractedKnowledgeItem]

"""Database enum values used by the knowledge models."""

from enum import StrEnum


class KnowledgeSourceType(StrEnum):
    """Kinds of knowledge sources accepted by the application."""

    FILE = "file"
    MANUAL = "manual"


class KnowledgeSourceStatus(StrEnum):
    """Processing states for a knowledge source."""

    UPLOADED = "uploaded"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    SUCCESS = "success"


class KnowledgeCardinality(StrEnum):
    """Whether a knowledge type describes one or multiple values."""

    ONE = "one"
    MANY = "many"

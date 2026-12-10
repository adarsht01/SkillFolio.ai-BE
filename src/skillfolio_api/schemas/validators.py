"""Shared validation rules for profile identity fields."""

import re

from skillfolio_api.core.error_messages import ErrorMessages

USERNAME_PATTERN = r"^[A-Za-z_.-][A-Za-z0-9_.-]{3,63}$"
_USERNAME_REGEX = re.compile(USERNAME_PATTERN)


def validate_user_name(value: str) -> str:
    """Trim and validate a username, which must not start with a digit."""
    normalized_value = value.strip()
    if not _USERNAME_REGEX.fullmatch(normalized_value):
        raise ValueError(ErrorMessages.INVALID_USERNAME)
    return normalized_value


def validate_person_name(value: str, field_name: str) -> str:
    """Trim and validate a name containing at least two letters and no symbols."""
    normalized_value = value.strip()
    if len(normalized_value) < 2 or not normalized_value.isalpha():
        raise ValueError(ErrorMessages.INVALID_PERSON_NAME.format(field_name=field_name))
    return normalized_value

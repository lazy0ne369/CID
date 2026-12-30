"""Structured validation errors for the v1 CLI input contract."""

from dataclasses import dataclass
from enum import StrEnum


class ValidationErrorCode(StrEnum):
    EMPTY_LOG = "empty_log"
    UNREADABLE_LOG = "unreadable_log"
    LOG_TOO_LARGE = "log_too_large"
    INVALID_ENCODING = "invalid_encoding"
    INVALID_SIZE_LIMIT = "invalid_size_limit"


@dataclass(frozen=True, slots=True)
class ValidationErrorV1:
    code: ValidationErrorCode
    field: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code.value, "field": self.field, "message": self.message}


class InputValidationError(Exception):
    """An input failure carrying a stable, serializable error record."""

    def __init__(self, error: ValidationErrorV1) -> None:
        super().__init__(error.message)
        self.error = error


def validation_error(
    code: ValidationErrorCode, field: str, message: str
) -> InputValidationError:
    return InputValidationError(
        ValidationErrorV1(code=code, field=field, message=message)
    )

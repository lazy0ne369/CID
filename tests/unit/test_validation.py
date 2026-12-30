import pytest

from investigator.validation import (
    InputValidationError,
    ValidationErrorCode,
    ValidationErrorV1,
)


def test_validation_error_has_stable_json_fields():
    error = ValidationErrorV1(
        code=ValidationErrorCode.EMPTY_LOG,
        field="log",
        message="Log input is empty.",
    )

    assert error.to_dict() == {
        "code": "empty_log",
        "field": "log",
        "message": "Log input is empty.",
    }


def test_input_validation_error_exposes_structured_error():
    error = ValidationErrorV1(
        code=ValidationErrorCode.LOG_TOO_LARGE,
        field="log",
        message="Log exceeds configured byte limit.",
    )

    with pytest.raises(InputValidationError) as raised:
        raise InputValidationError(error)

    assert raised.value.error is error

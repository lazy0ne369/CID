from io import BytesIO

import pytest

from investigator.ingestion import load_log
from investigator.validation import InputValidationError, ValidationErrorCode


class ReadLimitSpy(BytesIO):
    def __init__(self, value: bytes):
        super().__init__(value)
        self.requested_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.requested_sizes.append(size)
        return super().read(size)


def test_loads_github_actions_file_and_redacts_before_returning(tmp_path):
    path = tmp_path / "actions.log"
    path.write_text(
        "##[group]pytest\npassword=synthetic-password\n##[endgroup]\n",
        encoding="utf-8",
    )

    log = load_log(path, max_log_bytes=1000)

    assert log.source == "file"
    assert log.source_path == str(path)
    assert log.format == "github_actions"
    assert "synthetic-password" not in log.redacted_text
    assert "[REDACTED:password]" in log.redacted_text


def test_loads_github_workflow_command_markers_from_stdin():
    log = load_log(None, stdin=BytesIO(b"::group::build\n::warning::notice\n"))

    assert log.source == "stdin"
    assert log.source_path is None
    assert log.format == "github_actions"


@pytest.mark.parametrize(
    "content",
    [
        b"##[group]step",
        b"##[endgroup]",
        b"##[error]bad",
        b"##[warning]notice",
        b"::group::step",
        b"::endgroup::",
        b"::error::bad",
        b"::warning::notice",
    ],
)
def test_detects_all_approved_github_actions_markers(content):
    log = load_log(None, stdin=BytesIO(content))

    assert log.format == "github_actions"


def test_unrecognized_log_uses_plain_text_fallback():
    log = load_log(None, stdin=BytesIO(b"ordinary build output\n"))

    assert log.format == "plain_text"


def test_rejects_empty_log():
    with pytest.raises(InputValidationError) as raised:
        load_log(None, stdin=BytesIO(b""))

    assert raised.value.error.code is ValidationErrorCode.EMPTY_LOG


def test_rejects_missing_file_as_unreadable(tmp_path):
    with pytest.raises(InputValidationError) as raised:
        load_log(tmp_path / "missing.log")

    assert raised.value.error.code is ValidationErrorCode.UNREADABLE_LOG


def test_rejects_invalid_utf8():
    with pytest.raises(InputValidationError) as raised:
        load_log(None, stdin=BytesIO(b"\xff"))

    assert raised.value.error.code is ValidationErrorCode.INVALID_ENCODING


def test_rejects_input_over_limit_after_bounded_read():
    reader = ReadLimitSpy(b"12345")

    with pytest.raises(InputValidationError) as raised:
        load_log(None, max_log_bytes=4, stdin=reader)

    assert raised.value.error.code is ValidationErrorCode.LOG_TOO_LARGE
    assert reader.requested_sizes == [5]


def test_accepts_exact_limit_and_allows_a_configured_limit():
    reader = ReadLimitSpy(b"12345")

    log = load_log(None, max_log_bytes=5, stdin=reader)

    assert log.redacted_text == "12345"
    assert reader.requested_sizes == [6]


def test_missing_repository_and_manual_metadata_remain_valid_partial_input():
    log = load_log(None, stdin=BytesIO(b"plain log"))

    assert log.redacted_text == "plain log"
    assert log.source == "stdin"


def test_file_loader_reads_at_most_limit_plus_one_bytes(tmp_path, monkeypatch):
    path = tmp_path / "large.log"
    reader = ReadLimitSpy(b"12345")
    monkeypatch.setattr(type(path), "open", lambda self, mode: reader)

    with pytest.raises(InputValidationError) as raised:
        load_log(path, max_log_bytes=4)

    assert raised.value.error.code is ValidationErrorCode.LOG_TOO_LARGE
    assert reader.requested_sizes == [5]

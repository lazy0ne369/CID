"""Bounded file/stdin log loading and minimal format recognition."""

import re
import sys
from pathlib import Path
from typing import BinaryIO

from investigator.input_model import LogInputV1
from investigator.redaction import redact_secrets
from investigator.validation import (
    ValidationErrorCode,
    validation_error,
)

DEFAULT_MAX_LOG_BYTES = 5_000_000
_ACTIONS_MARKER = re.compile(
    r"##\[(?:group|endgroup|error|warning)\]"
    r"|::(?:group::|endgroup::|error|warning)",
    re.IGNORECASE,
)


def _read_limited(
    path: str | Path | None,
    max_log_bytes: int,
    stdin: BinaryIO | None,
) -> tuple[bytes, str, str | None]:
    read_size = max_log_bytes + 1
    if path is None:
        stream = stdin if stdin is not None else sys.stdin.buffer
        try:
            return stream.read(read_size), "stdin", None
        except OSError as error:
            raise validation_error(
                ValidationErrorCode.UNREADABLE_LOG,
                "log",
                "Could not read log input from stdin.",
            ) from error

    source_path = str(path)
    try:
        with Path(path).open("rb") as source:
            return source.read(read_size), "file", source_path
    except OSError as error:
        raise validation_error(
            ValidationErrorCode.UNREADABLE_LOG,
            "log_file",
            "Could not read the log file.",
        ) from error


def load_log(
    path: str | Path | None,
    max_log_bytes: int = DEFAULT_MAX_LOG_BYTES,
    stdin: BinaryIO | None = None,
) -> LogInputV1:
    """Read a log with a strict byte bound, detect its coarse format, and redact it."""
    if max_log_bytes <= 0:
        raise validation_error(
            ValidationErrorCode.INVALID_SIZE_LIMIT,
            "max_log_bytes",
            "Maximum log size must be a positive number of bytes.",
        )

    raw, source, source_path = _read_limited(path, max_log_bytes, stdin)
    if len(raw) > max_log_bytes:
        raise validation_error(
            ValidationErrorCode.LOG_TOO_LARGE,
            "log",
            f"Log exceeds the configured limit of {max_log_bytes} bytes.",
        )
    if not raw.strip():
        raise validation_error(
            ValidationErrorCode.EMPTY_LOG,
            "log",
            "Log input is empty.",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise validation_error(
            ValidationErrorCode.INVALID_ENCODING,
            "log",
            "Log input must be valid UTF-8.",
        ) from error

    redacted = redact_secrets(text)
    return LogInputV1(
        source=source,  # type: ignore[arg-type]
        source_path=source_path,
        format="github_actions" if _ACTIONS_MARKER.search(text) else "plain_text",
        redacted_text=redacted.text,
        redactions=redacted.spans,
    )

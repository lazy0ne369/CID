"""Deterministic secret redaction with references into sanitized text."""

import re
from dataclasses import dataclass

from investigator.input_model import RedactionSpanV1


@dataclass(frozen=True, slots=True)
class RedactionResult:
    text: str
    spans: tuple[RedactionSpanV1, ...]


_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key",
        re.compile(
            r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----.*?"
            r"(?:-----END (?:[A-Z0-9]+ )?PRIVATE KEY-----|\Z)",
            re.DOTALL,
        ),
    ),
    (
        "authorization",
        re.compile(r"(?i)\bAuthorization\s*:\s*(?:Bearer|Basic)\s+[^\s\r\n,;]+"),
    ),
    (
        "github_pat",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    ),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[^\s\r\n,;]+")),
    (
        "assignment",
        re.compile(
            r"(?i)\b(?P<name>AWS_SECRET_ACCESS_KEY|AWS_ACCESS_KEY_ID|"
            r"PASSWORD|SECRET|TOKEN)\s*=\s*[\"']?"
            r"(?P<value>[^\s\r\n,;\"']+)"
        ),
    ),
)
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def _assignment_type(name: str) -> str:
    normalized = name.lower()
    if normalized == "aws_secret_access_key":
        return "aws_secret_key"
    if normalized == "aws_access_key_id":
        return "aws_access_key"
    return normalized


def _line_number(text: str, offset: int) -> int:
    return len(_LINE_BREAK.findall(text, 0, offset)) + 1


def redact_secrets(text: str) -> RedactionResult:
    """Replace common credential forms and return spans into the result."""
    candidates: list[tuple[int, int, int, str]] = []
    for priority, (kind, pattern) in enumerate(_PATTERNS):
        for match in pattern.finditer(text):
            match_kind = (
                _assignment_type(match.group("name")) if kind == "assignment" else kind
            )
            candidates.append((match.start(), match.end(), priority, match_kind))

    candidates.sort(key=lambda item: (item[0], item[2], -(item[1] - item[0])))
    selected: list[tuple[int, int, str]] = []
    source_end = -1
    for start, end, _priority, kind in candidates:
        if start < source_end:
            continue
        selected.append((start, end, kind))
        source_end = end

    output: list[str] = []
    spans: list[RedactionSpanV1] = []
    source_offset = 0
    output_offset = 0
    for start, end, kind in selected:
        unchanged = text[source_offset:start]
        output.append(unchanged)
        output_offset += len(unchanged)

        marker = f"[REDACTED:{kind}]"
        marker_offset = output_offset
        output.append(marker)
        output_offset += len(marker)

        if kind == "private_key":
            newlines = _LINE_BREAK.findall(text[start:end])
            preserved_breaks = "".join(newlines)
            output.append(preserved_breaks)
            output_offset += len(preserved_breaks)

        redacted_prefix = "".join(output)
        spans.append(
            RedactionSpanV1(
                type=kind,
                start_offset=marker_offset,
                end_offset=marker_offset + len(marker),
                line_number=_line_number(redacted_prefix, marker_offset),
            )
        )
        source_offset = end

    output.append(text[source_offset:])
    return RedactionResult(text="".join(output), spans=tuple(spans))

"""Extract GitHub Actions step spans and deterministic log observations."""

import re

from investigator.result_model import (
    ExtractedFindingV1,
    FindingKind,
    NormalizedLogV1,
    StepSpanV1,
)

_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z\s+")
_START = re.compile(r"^(?:##\[group\]|::group::)(.*)$")
_END = re.compile(r"^(?:##\[endgroup\]|::endgroup::)\s*$")
_PATTERNS = (
    (
        FindingKind.INSTALL_FAILURE,
        re.compile(
            r"(?i)ResolutionImpossible|No matching distribution found|"
            r"Could not build wheels|build backend|"
            r"Could not fetch URL.*(?:/simple/|HTTP|network|connection)|"
            r"(?:HTTP|network).*(?:pip|install)|(?:pip|install).*(?:HTTP|network)"
        ),
    ),
    (
        FindingKind.DEPENDENCY,
        re.compile(r"(?i)ModuleNotFoundError|ImportError|No module named"),
    ),
    (
        FindingKind.PYTHON_ERROR,
        re.compile(
            r"\b(?:SyntaxError|IndentationError)\b|Traceback \(most recent call last\):"
        ),
    ),
    (
        FindingKind.PYTEST_FAILURE,
        re.compile(
            r"(?i)\bFAILED\s+([^\s]+)|"
            r"\bERRORS?\s+.*(?:short test summary|during collection)|"
            r"ERROR collecting"
        ),
    ),
    (
        FindingKind.PYTEST_SUMMARY,
        re.compile(r"(?i)\b\d+\s+(?:failed|error|errors)\b"),
    ),
    (FindingKind.ASSERTION, re.compile(r"\bAssertionError\b")),
    (
        FindingKind.WORKFLOW_ERROR,
        re.compile(r"^(?:##\[error\]|::error(?:\s+[^:]*)?::)"),
    ),
    (
        FindingKind.WORKFLOW_WARNING,
        re.compile(r"^(?:##\[warning\]|::warning(?:\s+[^:]*)?::)"),
    ),
    (
        FindingKind.COMMAND_EXIT,
        re.compile(r"Process completed with exit code (-?\d+)"),
    ),
)


def _logical_line(line: str) -> str:
    return _TIMESTAMP.sub("", line, count=1)


def parse_steps(log: NormalizedLogV1) -> tuple[StepSpanV1, ...]:
    """Parse nested group markers; retain spans through EOF when unclosed."""
    stack: list[tuple[str, int]] = []
    spans: list[StepSpanV1] = []
    for number, raw_line in enumerate(log.matching_text.splitlines(), start=1):
        line = _logical_line(raw_line)
        start = _START.match(line)
        if start:
            name = start.group(1).strip()
            stack.append((name or "unknown", number))
            continue
        if _END.match(line) and stack:
            name, start_line = stack.pop()
            spans.append(
                StepSpanV1(
                    tuple(item[0] for item in [*stack, (name, start_line)]),
                    start_line,
                    number,
                    True,
                )
            )
    end_line = log.line_count
    while stack:
        name, start_line = stack.pop()
        spans.append(
            StepSpanV1(
                tuple(item[0] for item in [*stack, (name, start_line)]),
                start_line,
                end_line,
                False,
            )
        )
    return tuple(sorted(spans, key=lambda span: (span.start_line, len(span.step_path))))


def _path_at(line_number: int, steps: tuple[StepSpanV1, ...]) -> tuple[str, ...] | None:
    active = [span for span in steps if span.start_line <= line_number <= span.end_line]
    return (
        max(active, key=lambda span: len(span.step_path)).step_path if active else None
    )


def extract_findings(
    log: NormalizedLogV1, steps: tuple[StepSpanV1, ...]
) -> tuple[ExtractedFindingV1, ...]:
    """Extract supported observations while preserving one-based source lines."""
    findings: list[ExtractedFindingV1] = []
    for number, line in enumerate(log.matching_text.splitlines(), start=1):
        logical = _logical_line(line)
        for kind, pattern in _PATTERNS:
            match = pattern.search(logical)
            if match is None:
                continue
            test_id = None
            if kind is FindingKind.PYTEST_FAILURE and match.lastindex:
                test_id = match.group(1)
            exit_code = (
                int(match.group(1)) if kind is FindingKind.COMMAND_EXIT else None
            )
            findings.append(
                ExtractedFindingV1(
                    finding_id=f"F{len(findings) + 1:04d}",
                    kind=kind,
                    message=logical.strip(),
                    line_number=number,
                    step_path=_path_at(number, steps),
                    test_id=test_id,
                    exit_code=exit_code,
                )
            )
    return tuple(findings)

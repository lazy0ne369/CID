"""Create sanitized line-range evidence linked to extracted findings."""

from investigator.result_model import (
    EvidenceItemV1,
    ExtractedFindingV1,
    NormalizedLogV1,
    StepSpanV1,
)


def collect_evidence(
    log: NormalizedLogV1,
    findings: tuple[ExtractedFindingV1, ...],
    steps: tuple[StepSpanV1, ...],
    context_lines: int = 2,
) -> tuple[EvidenceItemV1, ...]:
    """Collect a bounded excerpt around each observed finding."""
    if context_lines < 0:
        raise ValueError("context_lines must be non-negative")
    lines = log.display_text.splitlines()
    result: list[EvidenceItemV1] = []
    for index, finding in enumerate(findings, start=1):
        start = max(1, finding.line_number - context_lines)
        end = min(log.line_count, finding.line_number + context_lines)
        result.append(
            EvidenceItemV1(
                evidence_id=f"E{index:04d}",
                line_start=start,
                line_end=end,
                step_path=finding.step_path,
                excerpt="\n".join(lines[start - 1 : end]),
                finding_ids=(finding.finding_id,),
            )
        )
    return tuple(result)

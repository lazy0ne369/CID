"""Secret-safe serialization for investigation reports."""

from typing import Any

from investigator.redaction import redact_secrets
from investigator.report_model import (
    InvestigationReportV3,
    InvestigationReportV4,
    InvestigationReportV5,
    InvestigationReportV6,
)


def _sanitize(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value).text
    if isinstance(value, dict):
        return {key: _sanitize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    return value


def serialize_report(
    report: (
        InvestigationReportV3
        | InvestigationReportV4
        | InvestigationReportV5
        | InvestigationReportV6
    ),
) -> dict[str, object]:
    """Return the versioned report with untrusted text redacted recursively."""
    return _sanitize(report.to_dict())

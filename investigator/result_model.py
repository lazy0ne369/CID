"""Versioned result types for deterministic log investigation."""

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class FindingKind(StrEnum):
    DEPENDENCY = "dependency"
    INSTALL_FAILURE = "install_failure"
    PYTHON_ERROR = "python_error"
    PYTEST_FAILURE = "pytest_failure"
    PYTEST_SUMMARY = "pytest_summary"
    ASSERTION = "assertion"
    COMMAND_EXIT = "command_exit"
    WORKFLOW_ERROR = "workflow_error"
    WORKFLOW_WARNING = "workflow_warning"


class FailureCategory(StrEnum):
    MISSING_DEPENDENCY = "missing_dependency"
    DEPENDENCY_INSTALL_FAILURE = "dependency_install_failure"
    TEST_FAILURE = "test_failure"
    SYNTAX_OR_RUNTIME_ERROR = "syntax_or_runtime_error"
    COMMAND_EXIT_FAILURE = "command_exit_failure"
    UNKNOWN = "unknown"


class SpecificityTier(StrEnum):
    ROOT_CAUSE = "root_cause"
    TEST_SYMPTOM = "test_symptom"
    EXIT_SYMPTOM = "exit_symptom"


class EvidenceStrength(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class NormalizedLogV1:
    display_text: str
    matching_text: str
    line_count: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StepSpanV1:
    step_path: tuple[str, ...]
    start_line: int
    end_line: int
    closed: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ExtractedFindingV1:
    finding_id: str
    kind: FindingKind
    message: str
    line_number: int
    step_path: tuple[str, ...] | None
    test_id: str | None = None
    exit_code: int | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class EvidenceItemV1:
    evidence_id: str
    line_start: int
    line_end: int
    step_path: tuple[str, ...] | None
    excerpt: str
    finding_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DiagnosisResultV1:
    rule_id: str
    category: FailureCategory
    specificity_tier: SpecificityTier
    evidence_strength: EvidenceStrength
    rationale: str
    evidence_ids: tuple[str, ...]
    recommended_next_action: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class UnknownOutcomeV1:
    rule_id: str
    category: FailureCategory
    rationale: str
    evidence_ids: tuple[str, ...]
    evidence_strength: EvidenceStrength
    recommended_next_action: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DiagnosisReportV1:
    diagnoses: tuple[DiagnosisResultV1, ...]
    unknown_outcome: UnknownOutcomeV1 | None

    def to_dict(self) -> dict[str, object]:
        return {
            "diagnoses": [diagnosis.to_dict() for diagnosis in self.diagnoses],
            "unknown_outcome": (
                self.unknown_outcome.to_dict() if self.unknown_outcome else None
            ),
        }

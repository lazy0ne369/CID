"""Versioned investigation report models and JSON-compatible serializers."""

from dataclasses import asdict, dataclass
from typing import Literal

from investigator.input_model import InvestigationInputV1
from investigator.reasoning.models import LocalModelReasoningV1
from investigator.repository_model import CorrelationResultV1 as GitCorrelationResultV1
from investigator.repository_model import RepositoryContextV1 as GitRepositoryContextV1
from investigator.result_model import (
    DiagnosisResultV1,
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FailureCategory,
    NormalizedLogV1,
    SpecificityTier,
    StepSpanV1,
    UnknownOutcomeV1,
)
from investigator.verification.models import VerificationRunV2


@dataclass(frozen=True, slots=True)
class InvestigationV1:
    investigation_id: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ChangedFileV1:
    status: str
    path: str
    previous_path: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CommitSummaryV1:
    commit_sha: str
    short_sha: str
    author_date: str
    subject: str
    changed_files: tuple[ChangedFileV1, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "commit_sha": self.commit_sha,
            "short_sha": self.short_sha,
            "author_date": self.author_date,
            "subject": self.subject,
            "changed_files": [item.to_dict() for item in self.changed_files],
        }


@dataclass(frozen=True, slots=True)
class RepositoryContextV1:
    status: Literal["not_provided", "available", "partial", "unavailable"]
    repository_path: str | None = None
    branch: str | None = None
    anchor_commit: str | None = None
    is_shallow: bool | None = None
    workflow_paths: tuple[str, ...] = ()
    commits: tuple[CommitSummaryV1, ...] = ()
    warning: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "repository_path": self.repository_path,
            "branch": self.branch,
            "anchor_commit": self.anchor_commit,
            "is_shallow": self.is_shallow,
            "workflow_paths": list(self.workflow_paths),
            "commits": [item.to_dict() for item in self.commits],
            "warning": self.warning,
        }


@dataclass(frozen=True, slots=True)
class CorrelationResultV1:
    correlation_id: str
    rule_id: str
    basis: str
    strength: EvidenceStrength
    hypothesis: str
    evidence_ids: tuple[str, ...]
    commit_sha: str | None = None
    path: str | None = None

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["strength"] = self.strength.value
        result["evidence_ids"] = list(self.evidence_ids)
        return result


@dataclass(frozen=True, slots=True)
class DiagnosisV2:
    diagnosis_id: str
    rule_id: str
    category: FailureCategory
    specificity_tier: SpecificityTier
    evidence_strength: EvidenceStrength
    rationale: str
    evidence_ids: tuple[str, ...]
    rank: int

    @classmethod
    def from_v1(cls, diagnosis: DiagnosisResultV1, rank: int) -> "DiagnosisV2":
        return cls(
            diagnosis_id=f"diagnosis-{rank}",
            rule_id=diagnosis.rule_id,
            category=diagnosis.category,
            specificity_tier=diagnosis.specificity_tier,
            evidence_strength=diagnosis.evidence_strength,
            rationale=diagnosis.rationale,
            evidence_ids=diagnosis.evidence_ids,
            rank=rank,
        )

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["category"] = self.category.value
        result["specificity_tier"] = self.specificity_tier.value
        result["evidence_strength"] = self.evidence_strength.value
        result["evidence_ids"] = list(self.evidence_ids)
        return result


@dataclass(frozen=True, slots=True)
class UnknownOutcomeV2:
    rule_id: str
    category: Literal["unknown"]
    rationale: str
    evidence_ids: tuple[str, ...]
    evidence_strength: EvidenceStrength

    @classmethod
    def from_v1(cls, outcome: UnknownOutcomeV1) -> "UnknownOutcomeV2":
        return cls(
            rule_id=outcome.rule_id,
            category=outcome.category.value,
            rationale=outcome.rationale,
            evidence_ids=outcome.evidence_ids,
            evidence_strength=outcome.evidence_strength,
        )

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["evidence_ids"] = list(self.evidence_ids)
        result["evidence_strength"] = self.evidence_strength.value
        return result


@dataclass(frozen=True, slots=True)
class RecommendationV1:
    recommendation_id: str
    diagnosis_id: str | None
    ordinal: int
    action: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class VerificationRunV1:
    verification_run_id: str
    status: Literal["passed", "failed", "inconclusive"]
    check_name: str
    command: tuple[str, ...]
    started_at: str
    finished_at: str | None
    exit_code: int | None
    redacted_output: str

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["command"] = list(self.command)
        return result


@dataclass(frozen=True, slots=True)
class LifecycleStatusV1:
    investigation_status: Literal["created", "processing", "completed", "failed"]
    diagnosis_status: Literal["diagnosed", "insufficient_evidence", "unknown"]
    verification_status: Literal["not_run", "passed", "failed", "inconclusive"]

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class InvestigationReportV3:
    investigation: InvestigationV1
    input: InvestigationInputV1
    normalized_log: NormalizedLogV1
    steps: tuple[StepSpanV1, ...]
    findings: tuple[ExtractedFindingV1, ...]
    evidence: tuple[EvidenceItemV1, ...]
    repository_context: RepositoryContextV1 | None
    correlations: tuple[CorrelationResultV1, ...]
    diagnoses: tuple[DiagnosisV2, ...]
    unknown_outcome: UnknownOutcomeV2 | None
    recommendations: tuple[RecommendationV1, ...]
    lifecycle: LifecycleStatusV1
    verification_runs: tuple[VerificationRunV1, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 3,
            "investigation": self.investigation.to_dict(),
            "input": self.input.to_dict(),
            "normalized_log": self.normalized_log.to_dict(),
            "steps": [item.to_dict() for item in self.steps],
            "findings": [item.to_dict() for item in self.findings],
            "evidence": [item.to_dict() for item in self.evidence],
            "repository_context": (
                self.repository_context.to_dict()
                if self.repository_context is not None
                else None
            ),
            "correlations": [item.to_dict() for item in self.correlations],
            "diagnoses": [item.to_dict() for item in self.diagnoses],
            "unknown_outcome": (
                self.unknown_outcome.to_dict()
                if self.unknown_outcome is not None
                else None
            ),
            "recommendations": [item.to_dict() for item in self.recommendations],
            "lifecycle": self.lifecycle.to_dict(),
            "verification_runs": [item.to_dict() for item in self.verification_runs],
        }


@dataclass(frozen=True, slots=True)
class InvestigationReportV4:
    """Phase 3/4/5 report with versioned verification-run records."""

    base: InvestigationReportV3
    verification_runs_v2: tuple[VerificationRunV2, ...]

    @property
    def input(self) -> InvestigationInputV1:
        return self.base.input

    def __getattr__(self, name: str) -> object:
        return getattr(self.base, name)

    def to_dict(self) -> dict[str, object]:
        result = self.base.to_dict()
        result["schema_version"] = 4
        runs: list[dict[str, object]] = []
        for run in self.verification_runs_v2:
            runs.append(
                {
                    "verification_run_id": run.verification_run_id,
                    "investigation_id": run.investigation_id,
                    "check_id": run.check_id,
                    "argv": list(run.argv),
                    "isolation_mode": run.isolation_mode,
                    "approval_source": run.approval_source,
                    "started_at": run.started_at,
                    "finished_at": run.finished_at,
                    "duration_ms": run.duration_ms,
                    "exit_code": run.exit_code,
                    "status": run.status,
                    "stdout_excerpt": run.stdout_excerpt,
                    "stderr_excerpt": run.stderr_excerpt,
                    "stdout_truncated": run.stdout_truncated,
                    "stderr_truncated": run.stderr_truncated,
                    "reason_code": run.reason_code,
                }
            )
        result["verification_runs"] = runs
        return result


@dataclass(frozen=True, slots=True)
class InvestigationReportV5:
    """Phase 4 Git context added to the complete Phase 6 report envelope."""

    base: InvestigationReportV4
    repository_context: GitRepositoryContextV1
    correlations: tuple[GitCorrelationResultV1, ...]

    def __getattr__(self, name: str) -> object:
        return getattr(self.base, name)

    def to_dict(self) -> dict[str, object]:
        result = self.base.to_dict()
        result["schema_version"] = 5
        result["repository_context"] = self.repository_context.to_dict()
        result["correlations"] = [item.to_dict() for item in self.correlations]
        return result


@dataclass(frozen=True, slots=True)
class InvestigationReportV6:
    """Phase 7 optional local-model reasoning sibling added to v5 report envelope."""

    base: InvestigationReportV5
    local_model_reasoning: LocalModelReasoningV1

    def __getattr__(self, name: str) -> object:
        return getattr(self.base, name)

    def to_dict(self) -> dict[str, object]:
        result = self.base.to_dict()
        result["schema_version"] = 6
        result["local_model_reasoning"] = self.local_model_reasoning.to_dict()
        return result

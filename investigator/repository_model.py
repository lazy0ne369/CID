"""Immutable local Git context and hypothesis result contracts."""

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Literal

from investigator.result_model import EvidenceStrength


class RepositoryContextStatus(StrEnum):
    AVAILABLE = "available"
    NOT_PROVIDED = "not_provided"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class RepositoryReasonCode(StrEnum):
    PATH_NOT_FOUND = "path_not_found"
    NOT_GIT_WORKTREE = "not_git_worktree"
    GIT_UNAVAILABLE = "git_unavailable"
    REPOSITORY_UNREADABLE = "repository_unreadable"
    GIT_TIMEOUT = "git_timeout"
    GIT_COMMAND_FAILED = "git_command_failed"
    EMPTY_REPOSITORY = "empty_repository"
    INVALID_COMMIT_SHA = "invalid_commit_sha"
    COMMIT_NOT_FOUND = "commit_not_found"
    SHALLOW_HISTORY = "shallow_history"
    TRUNCATED_HISTORY = "truncated_history"


class ChangedFileStatus(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"


@dataclass(frozen=True, slots=True)
class ChangedFileV1:
    status: ChangedFileStatus
    path: str
    previous_path: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "status": self.status.value,
            "path": self.path,
            "previous_path": self.previous_path,
        }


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
    status: RepositoryContextStatus
    repo_path: str | None = None
    branch: str | None = None
    detached: bool | None = None
    shallow: bool | None = None
    truncated_history: bool = False
    anchor_commit_sha: str | None = None
    lookback_limit: int = 10
    commits: tuple[CommitSummaryV1, ...] = ()
    workflow_files: tuple[str, ...] = ()
    reason_code: RepositoryReasonCode | None = None
    warning_codes: tuple[RepositoryReasonCode, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "repo_path": self.repo_path,
            "branch": self.branch,
            "detached": self.detached,
            "shallow": self.shallow,
            "truncated_history": self.truncated_history,
            "anchor_commit_sha": self.anchor_commit_sha,
            "lookback_limit": self.lookback_limit,
            "commits": [item.to_dict() for item in self.commits],
            "workflow_files": list(self.workflow_files),
            "reason_code": self.reason_code.value if self.reason_code else None,
            "warning_codes": [item.value for item in self.warning_codes],
        }


@dataclass(frozen=True, slots=True)
class CorrelationResultV1:
    correlation_id: str
    rule_id: str
    relationship: Literal["hypothesis"]
    basis: str
    evidence_ids: tuple[str, ...]
    commit_sha: str | None
    file_path: str | None
    strength: EvidenceStrength
    hypothesis: str

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["strength"] = self.strength.value
        result["evidence_ids"] = list(self.evidence_ids)
        return result

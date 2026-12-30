"""Versioned, JSON-compatible investigation input data types."""

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True, slots=True)
class RedactionSpanV1:
    """A redacted marker's location in the sanitized log text."""

    type: str
    start_offset: int
    end_offset: int
    line_number: int

    def to_dict(self) -> dict[str, str | int]:
        return {
            "type": self.type,
            "start_offset": self.start_offset,
            "end_offset": self.end_offset,
            "line_number": self.line_number,
        }


@dataclass(frozen=True, slots=True)
class LogInputV1:
    """A bounded log input after secret redaction."""

    source: Literal["file", "stdin"]
    source_path: str | None
    format: Literal["github_actions", "plain_text"]
    redacted_text: str
    redactions: tuple[RedactionSpanV1, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "source_path": self.source_path,
            "format": self.format,
            "redacted_text": self.redacted_text,
            "redactions": [span.to_dict() for span in self.redactions],
        }


@dataclass(frozen=True, slots=True)
class RunMetadataV1:
    """Optional user-supplied workflow metadata."""

    job: str | None = None
    step: str | None = None
    commit: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {"job": self.job, "step": self.step, "commit": self.commit}


@dataclass(frozen=True, slots=True)
class InvestigationInputV1:
    """Complete v1 input envelope used by the CLI."""

    log: LogInputV1
    repository_path: str | None = None
    metadata: RunMetadataV1 = field(default_factory=RunMetadataV1)
    schema_version: Literal[1] = 1

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "log": self.log.to_dict(),
            "repository_path": self.repository_path,
            "metadata": self.metadata.to_dict(),
        }

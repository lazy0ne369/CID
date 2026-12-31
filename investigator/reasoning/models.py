"""Immutable models and status enums for optional local-model reasoning."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class LocalModelStatus(StrEnum):
    DISABLED = "disabled"
    COMPLETED = "completed"
    UNAVAILABLE = "unavailable"
    MODEL_MISSING = "model_missing"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    REJECTED_ENDPOINT = "rejected_endpoint"
    SKIPPED_INSUFFICIENT_CONTEXT = "skipped_insufficient_context"


class LocalModelReasonCode(StrEnum):
    FLAG_DISABLED = "flag_disabled"
    MODEL_NOT_CONFIGURED = "model_not_configured"
    NO_EVIDENCE_OR_FINDINGS = "no_evidence_or_findings"
    INVALID_URL = "invalid_url"
    UNSUPPORTED_SCHEME = "unsupported_scheme"
    EMBEDDED_CREDENTIALS = "embedded_credentials"
    NON_LOOPBACK_HOST = "non_loopback_host"
    UNEXPECTED_URL_COMPONENT = "unexpected_url_component"
    REDIRECT_BLOCKED = "redirect_blocked"
    CONNECTION_FAILED = "connection_failed"
    DNS_ERROR = "dns_error"
    MODEL_NOT_FOUND = "model_not_found"
    REQUEST_TIMEOUT = "request_timeout"
    HTTP_ERROR = "http_error"
    RESPONSE_TOO_LARGE = "response_too_large"
    MALFORMED_JSON = "malformed_json"
    INVALID_SCHEMA = "invalid_schema"
    NO_VALID_CITATIONS = "no_valid_citations"


@dataclass(frozen=True, slots=True)
class ModelHypothesisV1:
    claim: str
    rationale: str
    evidence_ids: tuple[str, ...]
    source: Literal["local_model_hypothesis"] = "local_model_hypothesis"

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "claim": self.claim,
            "rationale": self.rationale,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass(frozen=True, slots=True)
class LocalModelReasoningV1:
    enabled: bool
    status: LocalModelStatus
    model_name: str | None = None
    endpoint: str | None = None
    context_chars: int = 0
    context_truncated: bool = False
    duration_ms: int = 0
    explanation: str | None = None
    hypotheses: tuple[ModelHypothesisV1, ...] = ()
    suggested_checks: tuple[str, ...] = ()
    stated_limitations: tuple[str, ...] = ()
    dropped_invalid_citations_count: int = 0
    reason_code: LocalModelReasonCode | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "status": self.status.value,
            "model_name": self.model_name,
            "endpoint": self.endpoint,
            "context_chars": self.context_chars,
            "context_truncated": self.context_truncated,
            "duration_ms": self.duration_ms,
            "explanation": self.explanation,
            "hypotheses": [item.to_dict() for item in self.hypotheses],
            "suggested_checks": list(self.suggested_checks),
            "stated_limitations": list(self.stated_limitations),
            "dropped_invalid_citations_count": self.dropped_invalid_citations_count,
            "reason_code": (
                self.reason_code.value if self.reason_code is not None else None
            ),
        }


@dataclass(frozen=True, slots=True)
class ReasoningContextV1:
    payload_json: str
    context_chars: int
    context_truncated: bool
    supplied_evidence_ids: tuple[str, ...]
    active_failing_step: tuple[str, ...] | None
    has_sufficient_context: bool

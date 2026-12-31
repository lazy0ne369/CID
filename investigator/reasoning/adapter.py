"""High-level optional local-model reasoning adapter with deterministic fallback."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from investigator.reasoning.context import (
    DEFAULT_MAX_CONTEXT_CHARS,
    SYSTEM_PROMPT,
    build_reasoning_context,
)
from investigator.reasoning.endpoint import (
    DEFAULT_OLLAMA_URL,
    ResolverFn,
    validate_ollama_endpoint,
)
from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
)
from investigator.reasoning.ollama_client import (
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    OllamaChatClient,
    OllamaRawResponse,
)
from investigator.reasoning.validation import (
    DEFAULT_MAX_RESPONSE_BYTES,
    parse_and_validate_response,
)
from investigator.repository_model import CorrelationResultV1
from investigator.result_model import EvidenceItemV1, ExtractedFindingV1

if TYPE_CHECKING:
    from investigator.report_model import DiagnosisV2, UnknownOutcomeV2

TransportFn = Callable[..., OllamaRawResponse]


def run_local_model_reasoning(
    *,
    enabled: bool,
    findings: Sequence[ExtractedFindingV1],
    evidence: Sequence[EvidenceItemV1],
    diagnoses: Sequence[DiagnosisV2],
    unknown_outcome: UnknownOutcomeV2 | None,
    correlations: Sequence[CorrelationResultV1],
    ollama_url: str | None = None,
    ollama_model: str | None = None,
    timeout_seconds: int = DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    transport: TransportFn | None = None,
    resolver: ResolverFn | None = None,
) -> LocalModelReasoningV1:
    """Run optional loopback Ollama reasoning; always preserve deterministic output."""
    if not enabled:
        return LocalModelReasoningV1(
            enabled=False,
            status=LocalModelStatus.DISABLED,
            reason_code=LocalModelReasonCode.FLAG_DISABLED,
        )

    raw_url = ollama_url or os.environ.get("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_URL
    model_name = (
        ollama_model.strip()
        if ollama_model and ollama_model.strip()
        else (os.environ.get("OLLAMA_MODEL") or "").strip() or None
    )

    endpoint_check = validate_ollama_endpoint(raw_url, resolver=resolver)
    if not endpoint_check.ok or endpoint_check.canonical_url is None:
        return LocalModelReasoningV1(
            enabled=True,
            status=endpoint_check.status or LocalModelStatus.REJECTED_ENDPOINT,
            model_name=model_name,
            endpoint=None,
            reason_code=endpoint_check.reason_code or LocalModelReasonCode.INVALID_URL,
        )

    canonical_url = endpoint_check.canonical_url

    if model_name is None:
        return LocalModelReasoningV1(
            enabled=True,
            status=LocalModelStatus.MODEL_MISSING,
            model_name=None,
            endpoint=canonical_url,
            reason_code=LocalModelReasonCode.MODEL_NOT_CONFIGURED,
        )

    context = build_reasoning_context(
        findings=findings,
        evidence=evidence,
        diagnoses=diagnoses,
        unknown_outcome=unknown_outcome,
        correlations=correlations,
        max_context_chars=max_context_chars,
    )
    if not context.has_sufficient_context:
        return LocalModelReasoningV1(
            enabled=True,
            status=LocalModelStatus.SKIPPED_INSUFFICIENT_CONTEXT,
            model_name=model_name,
            endpoint=canonical_url,
            context_chars=context.context_chars,
            context_truncated=context.context_truncated,
            reason_code=LocalModelReasonCode.NO_EVIDENCE_OR_FINDINGS,
        )

    send = transport if transport is not None else OllamaChatClient().chat
    start = time.monotonic()
    raw = send(
        base_url=canonical_url,
        model=model_name,
        system_prompt=SYSTEM_PROMPT,
        user_payload=context.payload_json,
        timeout_seconds=timeout_seconds,
        max_response_bytes=max_response_bytes,
    )
    duration_ms = max(0, int((time.monotonic() - start) * 1000))

    if not raw.ok:
        return LocalModelReasoningV1(
            enabled=True,
            status=raw.status or LocalModelStatus.UNAVAILABLE,
            model_name=model_name,
            endpoint=canonical_url,
            context_chars=context.context_chars,
            context_truncated=context.context_truncated,
            duration_ms=duration_ms,
            reason_code=raw.reason_code or LocalModelReasonCode.CONNECTION_FAILED,
        )

    return parse_and_validate_response(
        raw.body,
        supplied_evidence_ids=context.supplied_evidence_ids,
        max_response_bytes=max_response_bytes,
        model_name=model_name,
        endpoint=canonical_url,
        context_chars=context.context_chars,
        context_truncated=context.context_truncated,
        duration_ms=duration_ms,
    )

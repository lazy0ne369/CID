"""Strict schema validation, citation gating, and redaction for model output."""

import json
from collections.abc import Sequence

from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
    ModelHypothesisV1,
)
from investigator.redaction import redact_secrets

DEFAULT_MAX_RESPONSE_BYTES = 262_144  # 256 KB
_REQUIRED_KEYS = frozenset(
    {"explanation", "hypotheses", "suggested_checks", "stated_limitations"}
)


def _invalid(
    reason_code: LocalModelReasonCode,
    *,
    model_name: str | None = None,
    endpoint: str | None = None,
    context_chars: int = 0,
    context_truncated: bool = False,
    duration_ms: int = 0,
    dropped_invalid_citations_count: int = 0,
) -> LocalModelReasoningV1:
    return LocalModelReasoningV1(
        enabled=True,
        status=LocalModelStatus.INVALID_OUTPUT,
        model_name=model_name,
        endpoint=endpoint,
        context_chars=context_chars,
        context_truncated=context_truncated,
        duration_ms=duration_ms,
        dropped_invalid_citations_count=dropped_invalid_citations_count,
        reason_code=reason_code,
    )


def _is_str_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _redact(text: str) -> str:
    return redact_secrets(text).text


def parse_and_validate_response(
    raw_body: bytes,
    *,
    supplied_evidence_ids: Sequence[str],
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    model_name: str | None = None,
    endpoint: str | None = None,
    context_chars: int = 0,
    context_truncated: bool = False,
    duration_ms: int = 0,
) -> LocalModelReasoningV1:
    """Validate Ollama /api/chat response shape, citations, and secret redaction."""
    if len(raw_body) > max_response_bytes:
        return _invalid(
            LocalModelReasonCode.RESPONSE_TOO_LARGE,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    try:
        envelope = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _invalid(
            LocalModelReasonCode.MALFORMED_JSON,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    if not isinstance(envelope, dict):
        return _invalid(
            LocalModelReasonCode.INVALID_SCHEMA,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    message = envelope.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        return _invalid(
            LocalModelReasonCode.INVALID_SCHEMA,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    try:
        content = json.loads(message["content"])
    except json.JSONDecodeError:
        return _invalid(
            LocalModelReasonCode.MALFORMED_JSON,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    if not isinstance(content, dict) or not _REQUIRED_KEYS <= content.keys():
        return _invalid(
            LocalModelReasonCode.INVALID_SCHEMA,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    explanation = content["explanation"]
    raw_hypotheses = content["hypotheses"]
    suggested_checks = content["suggested_checks"]
    stated_limitations = content["stated_limitations"]

    if (
        not isinstance(explanation, str)
        or not isinstance(raw_hypotheses, list)
        or not _is_str_list(suggested_checks)
        or not _is_str_list(stated_limitations)
    ):
        return _invalid(
            LocalModelReasonCode.INVALID_SCHEMA,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
        )

    allowed_ids = set(supplied_evidence_ids)
    accepted_hypotheses: list[ModelHypothesisV1] = []
    dropped_invalid_citations = 0

    for item in raw_hypotheses:
        if not isinstance(item, dict):
            return _invalid(
                LocalModelReasonCode.INVALID_SCHEMA,
                model_name=model_name,
                endpoint=endpoint,
                context_chars=context_chars,
                context_truncated=context_truncated,
                duration_ms=duration_ms,
                dropped_invalid_citations_count=dropped_invalid_citations,
            )
        claim = item.get("claim")
        rationale = item.get("rationale")
        raw_ids = item.get("evidence_ids")
        if (
            not isinstance(claim, str)
            or not claim.strip()
            or not isinstance(rationale, str)
            or not rationale.strip()
            or not _is_str_list(raw_ids)
        ):
            return _invalid(
                LocalModelReasonCode.INVALID_SCHEMA,
                model_name=model_name,
                endpoint=endpoint,
                context_chars=context_chars,
                context_truncated=context_truncated,
                duration_ms=duration_ms,
                dropped_invalid_citations_count=dropped_invalid_citations,
            )

        valid_ids: list[str] = []
        seen: set[str] = set()
        for evidence_id in raw_ids:
            if evidence_id in allowed_ids:
                if evidence_id not in seen:
                    valid_ids.append(evidence_id)
                    seen.add(evidence_id)
            else:
                dropped_invalid_citations += 1

        if not valid_ids:
            continue

        accepted_hypotheses.append(
            ModelHypothesisV1(
                claim=_redact(claim.strip()),
                rationale=_redact(rationale.strip()),
                evidence_ids=tuple(valid_ids),
                source="local_model_hypothesis",
            )
        )

    if not accepted_hypotheses:
        return _invalid(
            LocalModelReasonCode.NO_VALID_CITATIONS,
            model_name=model_name,
            endpoint=endpoint,
            context_chars=context_chars,
            context_truncated=context_truncated,
            duration_ms=duration_ms,
            dropped_invalid_citations_count=dropped_invalid_citations,
        )

    return LocalModelReasoningV1(
        enabled=True,
        status=LocalModelStatus.COMPLETED,
        model_name=model_name,
        endpoint=endpoint,
        context_chars=context_chars,
        context_truncated=context_truncated,
        duration_ms=duration_ms,
        explanation=_redact(explanation),
        hypotheses=tuple(accepted_hypotheses),
        suggested_checks=tuple(_redact(item) for item in suggested_checks),
        stated_limitations=tuple(_redact(item) for item in stated_limitations),
        dropped_invalid_citations_count=dropped_invalid_citations,
        reason_code=None,
    )

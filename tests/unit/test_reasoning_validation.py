import json

from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus
from investigator.reasoning.validation import parse_and_validate_response


def _envelope(content: str | dict) -> bytes:
    if isinstance(content, dict):
        content = json.dumps(content)
    return json.dumps(
        {
            "model": "qwen2:0.5b",
            "message": {"role": "assistant", "content": content},
            "done": True,
        }
    ).encode("utf-8")


def test_valid_response_with_real_citations_accepted_and_tagged() -> None:
    raw = _envelope(
        {
            "explanation": "The import failed because package foo is missing.",
            "hypotheses": [
                {
                    "claim": "Package foo is not installed in the test environment.",
                    "rationale": "Line 4 shows ModuleNotFoundError for foo.",
                    "evidence_ids": ["evidence-1", "evidence-1"],
                }
            ],
            "suggested_checks": ["Inspect pyproject.toml dependencies."],
            "stated_limitations": ["No lockfile was inspected."],
        }
    )

    result = parse_and_validate_response(
        raw,
        supplied_evidence_ids=("evidence-1", "evidence-2"),
    )

    assert result.status == LocalModelStatus.COMPLETED
    assert result.reason_code is None
    assert result.dropped_invalid_citations_count == 0
    assert len(result.hypotheses) == 1
    assert result.hypotheses[0].source == "local_model_hypothesis"
    assert result.hypotheses[0].evidence_ids == ("evidence-1",)
    assert result.explanation == "The import failed because package foo is missing."


def test_fabricated_citation_dropped_and_counted_when_valid_remains() -> None:
    raw = _envelope(
        {
            "explanation": "Two hypotheses proposed.",
            "hypotheses": [
                {
                    "claim": "Valid hypothesis",
                    "rationale": "Grounded in evidence-1.",
                    "evidence_ids": ["evidence-1", "evidence-999"],
                },
                {
                    "claim": "Hallucinated hypothesis",
                    "rationale": "Invents evidence-404.",
                    "evidence_ids": ["evidence-404"],
                },
            ],
            "suggested_checks": [],
            "stated_limitations": [],
        }
    )

    result = parse_and_validate_response(
        raw,
        supplied_evidence_ids=("evidence-1",),
    )

    assert result.status == LocalModelStatus.COMPLETED
    assert result.dropped_invalid_citations_count == 2
    assert len(result.hypotheses) == 1
    assert result.hypotheses[0].claim == "Valid hypothesis"
    assert result.hypotheses[0].evidence_ids == ("evidence-1",)


def test_all_invalid_citations_rejects_entire_response() -> None:
    raw = _envelope(
        {
            "explanation": "Unsupported explanation.",
            "hypotheses": [
                {
                    "claim": "Unsupported claim",
                    "rationale": "Invented evidence.",
                    "evidence_ids": ["evidence-fake"],
                }
            ],
            "suggested_checks": ["Run something"],
            "stated_limitations": [],
        }
    )

    result = parse_and_validate_response(
        raw,
        supplied_evidence_ids=("evidence-1",),
    )

    assert result.status == LocalModelStatus.INVALID_OUTPUT
    assert result.reason_code == LocalModelReasonCode.NO_VALID_CITATIONS
    assert result.dropped_invalid_citations_count == 1
    assert result.hypotheses == ()
    assert result.explanation is None
    assert result.suggested_checks == ()


def test_malformed_json_and_schema_errors_rejected() -> None:
    bad_outer = parse_and_validate_response(
        b"{not json", supplied_evidence_ids=("evidence-1",)
    )
    assert bad_outer.status == LocalModelStatus.INVALID_OUTPUT
    assert bad_outer.reason_code == LocalModelReasonCode.MALFORMED_JSON

    bad_inner = parse_and_validate_response(
        _envelope("{not inner json"),
        supplied_evidence_ids=("evidence-1",),
    )
    assert bad_inner.status == LocalModelStatus.INVALID_OUTPUT
    assert bad_inner.reason_code == LocalModelReasonCode.MALFORMED_JSON

    non_object = parse_and_validate_response(
        _envelope(["not", "an", "object"]),
        supplied_evidence_ids=("evidence-1",),
    )
    assert non_object.status == LocalModelStatus.INVALID_OUTPUT
    assert non_object.reason_code == LocalModelReasonCode.INVALID_SCHEMA

    missing_keys = parse_and_validate_response(
        _envelope({"explanation": "only one key"}),
        supplied_evidence_ids=("evidence-1",),
    )
    assert missing_keys.status == LocalModelStatus.INVALID_OUTPUT
    assert missing_keys.reason_code == LocalModelReasonCode.INVALID_SCHEMA


def test_oversized_response_rejected() -> None:
    raw = b" " * 100
    result = parse_and_validate_response(
        raw,
        supplied_evidence_ids=("evidence-1",),
        max_response_bytes=50,
    )
    assert result.status == LocalModelStatus.INVALID_OUTPUT
    assert result.reason_code == LocalModelReasonCode.RESPONSE_TOO_LARGE


def test_secrets_in_model_output_are_redacted() -> None:
    raw = _envelope(
        {
            "explanation": "Found password=my-leaked-password-123 in output.",
            "hypotheses": [
                {
                    "claim": (
                        "Token ghp_0123456789abcdefghijklmnopqrstuvwxyz01 "
                        "may be invalid."
                    ),
                    "rationale": "Authorization: Bearer leaked-bearer-token-value",
                    "evidence_ids": ["evidence-1"],
                }
            ],
            "suggested_checks": ["Check secret=another-leaked-secret."],
            "stated_limitations": ["Observed password=limit-secret."],
        }
    )

    result = parse_and_validate_response(
        raw,
        supplied_evidence_ids=("evidence-1",),
    )

    assert result.status == LocalModelStatus.COMPLETED
    combined = json.dumps(
        {
            "explanation": result.explanation,
            "claim": result.hypotheses[0].claim,
            "rationale": result.hypotheses[0].rationale,
            "checks": result.suggested_checks,
            "limitations": result.stated_limitations,
        }
    )
    assert "my-leaked-password-123" not in combined
    assert "ghp_0123456789abcdefghijklmnopqrstuvwxyz01" not in combined
    assert "leaked-bearer-token-value" not in combined
    assert "another-leaked-secret" not in combined
    assert "limit-secret" not in combined
    assert "[REDACTED:" in combined

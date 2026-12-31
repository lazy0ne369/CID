import json
import socket

from investigator.reasoning.adapter import run_local_model_reasoning
from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus
from investigator.reasoning.ollama_client import OllamaRawResponse
from investigator.result_model import EvidenceItemV1, ExtractedFindingV1, FindingKind


def _sample_evidence():
    findings = (
        ExtractedFindingV1(
            finding_id="finding-1",
            kind=FindingKind.DEPENDENCY,
            message="No module named foo",
            line_number=1,
            step_path=("Test",),
        ),
    )
    evidence = (
        EvidenceItemV1(
            evidence_id="evidence-1",
            line_start=1,
            line_end=1,
            step_path=("Test",),
            excerpt="ModuleNotFoundError: No module named 'foo'",
            finding_ids=("finding-1",),
        ),
    )
    return findings, evidence


def _loopback_resolver(host: str, port: int):
    return [(socket.AF_INET, 0, 0, "", ("127.0.0.1", port))]


def test_disabled_by_default_skips_all_calls() -> None:
    called = False

    def transport(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("transport must not be called when disabled")

    findings, evidence = _sample_evidence()
    result = run_local_model_reasoning(
        enabled=False,
        findings=findings,
        evidence=evidence,
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        transport=transport,
    )

    assert called is False
    assert result.enabled is False
    assert result.status == LocalModelStatus.DISABLED
    assert result.reason_code == LocalModelReasonCode.FLAG_DISABLED
    assert result.hypotheses == ()


def test_missing_model_config_returns_model_missing_without_network_call(
    monkeypatch,
) -> None:
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    called = False

    def transport(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("transport must not be called without model")

    findings, evidence = _sample_evidence()
    result = run_local_model_reasoning(
        enabled=True,
        findings=findings,
        evidence=evidence,
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        transport=transport,
        resolver=_loopback_resolver,
    )

    assert called is False
    assert result.enabled is True
    assert result.status == LocalModelStatus.MODEL_MISSING
    assert result.reason_code == LocalModelReasonCode.MODEL_NOT_CONFIGURED


def test_rejected_endpoint_returns_no_credentials_and_skips_transport() -> None:
    called = False

    def transport(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("transport must not be called for rejected endpoint")

    findings, evidence = _sample_evidence()
    result = run_local_model_reasoning(
        enabled=True,
        ollama_url="https://user:secret@example.com:11434",
        ollama_model="qwen2:0.5b",
        findings=findings,
        evidence=evidence,
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        transport=transport,
    )

    assert called is False
    assert result.status == LocalModelStatus.REJECTED_ENDPOINT
    assert result.reason_code == LocalModelReasonCode.EMBEDDED_CREDENTIALS
    assert result.endpoint is None


def test_insufficient_context_skips_transport() -> None:
    called = False

    def transport(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("transport must not be called with empty context")

    result = run_local_model_reasoning(
        enabled=True,
        ollama_model="qwen2:0.5b",
        findings=(),
        evidence=(),
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        transport=transport,
        resolver=_loopback_resolver,
    )

    assert called is False
    assert result.status == LocalModelStatus.SKIPPED_INSUFFICIENT_CONTEXT
    assert result.reason_code == LocalModelReasonCode.NO_EVIDENCE_OR_FINDINGS


def test_env_var_fallback_and_completed_happy_path(monkeypatch) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2:0.5b")
    seen: dict[str, object] = {}

    def transport(**kwargs):
        seen.update(kwargs)
        body = json.dumps(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "explanation": "Likely missing foo package.",
                            "hypotheses": [
                                {
                                    "claim": "foo missing",
                                    "rationale": "cited from evidence-1",
                                    "evidence_ids": ["evidence-1"],
                                }
                            ],
                            "suggested_checks": ["Check dependencies."],
                            "stated_limitations": ["Local summary only."],
                        }
                    )
                }
            }
        ).encode("utf-8")
        return OllamaRawResponse(ok=True, body=body)

    findings, evidence = _sample_evidence()
    result = run_local_model_reasoning(
        enabled=True,
        findings=findings,
        evidence=evidence,
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        transport=transport,
        resolver=_loopback_resolver,
    )

    assert seen["base_url"] == "http://localhost:11434"
    assert seen["model"] == "qwen2:0.5b"
    assert result.status == LocalModelStatus.COMPLETED
    assert result.endpoint == "http://localhost:11434"
    assert result.model_name == "qwen2:0.5b"
    assert result.context_chars > 0
    assert result.duration_ms >= 0
    assert result.hypotheses[0].source == "local_model_hypothesis"
    assert result.reason_code is None

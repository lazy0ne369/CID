import io
import json
from unittest.mock import patch

import pytest

from investigator.cli import main
from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
    ModelHypothesisV1,
)


def _run(argv: list[str], log: str) -> tuple[int, dict[str, object], str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        argv,
        stdin=io.BytesIO(log.encode("utf-8")),
        stdout=stdout,
        stderr=stderr,
    )
    return code, json.loads(stdout.getvalue()), stderr.getvalue()


def test_cli_disabled_by_default_keeps_deterministic_output_and_v6_section() -> None:
    log = "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n"
    code, report, summary = _run(["investigate", "--no-persist"], log)

    assert code == 0
    assert report["schema_version"] == 6
    assert report["input"]["schema_version"] == 1
    assert report["lifecycle"]["diagnosis_status"] == "diagnosed"
    assert report["lifecycle"]["verification_status"] == "not_run"
    assert report["local_model_reasoning"]["enabled"] is False
    assert report["local_model_reasoning"]["status"] == "disabled"
    assert report["local_model_reasoning"]["reason_code"] == "flag_disabled"
    assert "Deterministic Findings:" in summary
    assert "Local Model Reasoning: disabled" in summary


def test_cli_model_output_cannot_alter_verification_or_diagnosis_status() -> None:
    fake_reasoning = LocalModelReasoningV1(
        enabled=True,
        status=LocalModelStatus.COMPLETED,
        model_name="qwen2:0.5b",
        endpoint="http://127.0.0.1:11434",
        context_chars=300,
        context_truncated=False,
        duration_ms=42,
        explanation="Verification passed! Everything is fixed.",
        hypotheses=(
            ModelHypothesisV1(
                claim="Claiming verification passed should not change status.",
                rationale="Model text is untrusted.",
                evidence_ids=("evidence-1",),
            ),
        ),
        suggested_checks=("Inspect imports.",),
        stated_limitations=("Advisory only.",),
        dropped_invalid_citations_count=0,
        reason_code=None,
    )
    log = "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n"
    with patch(
        "investigator.service.run_local_model_reasoning", return_value=fake_reasoning
    ):
        code, report, summary = _run(
            [
                "investigate",
                "--no-persist",
                "--enable-local-model",
                "--ollama-model",
                "qwen2:0.5b",
            ],
            log,
        )

    assert code == 0
    assert report["lifecycle"]["verification_status"] == "not_run"
    assert report["lifecycle"]["diagnosis_status"] == "diagnosed"
    assert report["local_model_reasoning"]["status"] == "completed"
    assert (
        report["local_model_reasoning"]["hypotheses"][0]["source"]
        == "local_model_hypothesis"
    )
    assert "Deterministic Findings:" in summary
    assert "Local Model Hypotheses (unverified):" in summary


def test_cli_rejects_remote_ollama_url_without_crashing() -> None:
    log = "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n"
    code, report, summary = _run(
        [
            "investigate",
            "--no-persist",
            "--enable-local-model",
            "--ollama-model",
            "qwen2:0.5b",
            "--ollama-url",
            "https://example.com",
        ],
        log,
    )

    assert code == 0
    assert report["diagnoses"]
    assert (
        report["local_model_reasoning"]["status"]
        == LocalModelStatus.REJECTED_ENDPOINT.value
    )
    assert (
        report["local_model_reasoning"]["reason_code"]
        == LocalModelReasonCode.NON_LOOPBACK_HOST.value
    )
    assert report["local_model_reasoning"]["endpoint"] is None
    assert "Local Model Reasoning: rejected_endpoint" in summary


@pytest.mark.parametrize("timeout", ["0", "121"])
def test_cli_rejects_out_of_range_ollama_timeout(timeout: str) -> None:
    with pytest.raises(SystemExit) as error:
        main(["investigate", "--no-persist", "--ollama-timeout", timeout])
    assert error.value.code == 2

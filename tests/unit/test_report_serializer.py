from investigator.input_model import InvestigationInputV1, LogInputV1, RunMetadataV1
from investigator.report_model import (
    InvestigationReportV3,
    InvestigationV1,
    LifecycleStatusV1,
    RepositoryContextV1,
)
from investigator.report_serializer import serialize_report
from investigator.result_model import NormalizedLogV1


def make_report() -> InvestigationReportV3:
    value = InvestigationInputV1(
        log=LogInputV1("stdin", None, "plain_text", "synthetic line"),
        repository_path="C:/repo/PASSWORD=synthetic-secret",
        metadata=RunMetadataV1(job="build", step=None, commit=None),
    )
    return InvestigationReportV3(
        investigation=InvestigationV1(
            "inv-serializer",
            "2026-12-30T00:00:00+00:00",
            "2026-12-30T00:00:00+00:00",
        ),
        input=value,
        normalized_log=NormalizedLogV1("synthetic line", "synthetic line", 1),
        steps=(),
        findings=(),
        evidence=(),
        repository_context=RepositoryContextV1(status="not_provided"),
        correlations=(),
        diagnoses=(),
        unknown_outcome=None,
        recommendations=(),
        lifecycle=LifecycleStatusV1("completed", "unknown", "not_run"),
        verification_runs=(),
    )


def test_serializer_emits_schema_v3() -> None:
    assert serialize_report(make_report())["schema_version"] == 3


def test_serializer_preserves_input_shape_and_redacts_free_text() -> None:
    result = serialize_report(make_report())

    assert set(result["input"]) == {
        "schema_version",
        "log",
        "repository_path",
        "metadata",
    }
    assert result["input"]["metadata"] == {"job": "build", "step": None, "commit": None}
    assert "synthetic-secret" not in result["input"]["repository_path"]
    assert "[REDACTED:" in result["input"]["repository_path"]


def test_serializer_handles_partial_repository_context() -> None:
    result = serialize_report(make_report())

    assert result["repository_context"]["status"] == "not_provided"
    assert result["correlations"] == []


def test_serializer_keeps_verification_not_run() -> None:
    result = serialize_report(make_report())

    assert result["lifecycle"]["verification_status"] == "not_run"
    assert result["verification_runs"] == []

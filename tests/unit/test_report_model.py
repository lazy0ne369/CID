import json

from investigator.input_model import InvestigationInputV1, LogInputV1, RunMetadataV1
from investigator.report_model import (
    DiagnosisV2,
    InvestigationReportV3,
    InvestigationV1,
    LifecycleStatusV1,
    RecommendationV1,
)
from investigator.result_model import (
    EvidenceStrength,
    FailureCategory,
    NormalizedLogV1,
    SpecificityTier,
)


def make_report() -> InvestigationReportV3:
    input_value = InvestigationInputV1(
        log=LogInputV1(
            source="stdin",
            source_path=None,
            format="plain_text",
            redacted_text="ModuleNotFoundError: No module named 'missing_pkg'",
        ),
        repository_path=None,
        metadata=RunMetadataV1(),
    )
    diagnosis = DiagnosisV2(
        diagnosis_id="diagnosis-1",
        rule_id="missing-dependency-v1",
        category=FailureCategory.MISSING_DEPENDENCY,
        specificity_tier=SpecificityTier.ROOT_CAUSE,
        evidence_strength=EvidenceStrength.HIGH,
        rationale="The log reports an import failure.",
        evidence_ids=("evidence-1",),
        rank=1,
    )
    recommendation = RecommendationV1(
        recommendation_id="recommendation-1",
        diagnosis_id=diagnosis.diagnosis_id,
        ordinal=0,
        action="Check the declared dependencies.",
    )
    return InvestigationReportV3(
        investigation=InvestigationV1(
            investigation_id="investigation-1",
            created_at="2026-12-30T00:00:00+00:00",
            updated_at="2026-12-30T00:00:00+00:00",
        ),
        input=input_value,
        normalized_log=NormalizedLogV1(
            display_text=input_value.log.redacted_text,
            matching_text=input_value.log.redacted_text,
            line_count=1,
        ),
        steps=(),
        findings=(),
        evidence=(),
        repository_context=None,
        correlations=(),
        diagnoses=(diagnosis,),
        unknown_outcome=None,
        recommendations=(recommendation,),
        lifecycle=LifecycleStatusV1(
            investigation_status="completed",
            diagnosis_status="diagnosed",
            verification_status="not_run",
        ),
        verification_runs=(),
    )


def test_report_v3_has_approved_top_level_sections() -> None:
    report = make_report().to_dict()

    assert report["schema_version"] == 3
    assert set(report) == {
        "schema_version",
        "investigation",
        "input",
        "normalized_log",
        "steps",
        "findings",
        "evidence",
        "repository_context",
        "correlations",
        "diagnoses",
        "unknown_outcome",
        "recommendations",
        "lifecycle",
        "verification_runs",
    }


def test_report_keeps_phase2_input_shape() -> None:
    report = make_report().to_dict()

    assert report["input"] == {
        "schema_version": 1,
        "log": {
            "source": "stdin",
            "source_path": None,
            "format": "plain_text",
            "redacted_text": "ModuleNotFoundError: No module named 'missing_pkg'",
            "redactions": [],
        },
        "repository_path": None,
        "metadata": {"job": None, "step": None, "commit": None},
    }


def test_report_serializes_dataclasses_to_json_values() -> None:
    assert json.loads(json.dumps(make_report().to_dict()))["schema_version"] == 3


def test_recommendation_is_not_embedded_in_diagnosis() -> None:
    report = make_report().to_dict()

    assert report["recommendations"][0]["action"] == "Check the declared dependencies."
    assert "recommended_next_action" not in report["diagnoses"][0]


def test_phase5_report_defaults_to_no_verification_runs() -> None:
    report = make_report().to_dict()

    assert report["lifecycle"]["verification_status"] == "not_run"
    assert report["verification_runs"] == []

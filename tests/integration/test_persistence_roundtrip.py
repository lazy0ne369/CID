from dataclasses import replace

from investigator.input_model import InvestigationInputV1, LogInputV1, RunMetadataV1
from investigator.persistence.store import (
    delete_report,
    initialize,
    list_reports,
    load_report,
    save_report,
    save_verification_run_v2,
)
from investigator.report_model import (
    ChangedFileV1,
    CommitSummaryV1,
    CorrelationResultV1,
    DiagnosisV2,
    InvestigationReportV3,
    InvestigationV1,
    LifecycleStatusV1,
    RecommendationV1,
    RepositoryContextV1,
    VerificationRunV1,
)
from investigator.result_model import (
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FailureCategory,
    FindingKind,
    NormalizedLogV1,
    SpecificityTier,
    StepSpanV1,
)
from investigator.verification.models import VerificationRunV2


def build_full_report() -> InvestigationReportV3:
    raw_log = "ModuleNotFoundError: No module named 'sample_pkg'"
    input_value = InvestigationInputV1(
        log=LogInputV1(
            source="stdin",
            source_path=None,
            format="github_actions",
            redacted_text=raw_log,
        ),
        repository_path="C:/synthetic/repository",
        metadata=RunMetadataV1(job="tests", step="pytest", commit="abc123"),
    )
    finding = ExtractedFindingV1(
        finding_id="finding-1",
        kind=FindingKind.DEPENDENCY,
        message="No module named sample_pkg",
        line_number=1,
        step_path=("Tests",),
    )
    evidence = EvidenceItemV1(
        evidence_id="evidence-1",
        line_start=1,
        line_end=1,
        step_path=("Tests",),
        excerpt=raw_log,
        finding_ids=(finding.finding_id,),
    )
    diagnosis = DiagnosisV2(
        diagnosis_id="diagnosis-1",
        rule_id="missing-dependency-v1",
        category=FailureCategory.MISSING_DEPENDENCY,
        specificity_tier=SpecificityTier.ROOT_CAUSE,
        evidence_strength=EvidenceStrength.HIGH,
        rationale="The import failed.",
        evidence_ids=(evidence.evidence_id,),
        rank=1,
    )
    context = RepositoryContextV1(
        status="available",
        repository_path="C:/synthetic/repository",
        branch="main",
        anchor_commit="abc123",
        is_shallow=False,
        workflow_paths=(".github/workflows/ci.yml",),
        commits=(
            CommitSummaryV1(
                commit_sha="abc123",
                short_sha="abc123",
                author_date="2026-12-29T00:00:00+00:00",
                subject="Update dependency metadata",
                changed_files=(ChangedFileV1(status="M", path="pyproject.toml"),),
            ),
        ),
    )
    return InvestigationReportV3(
        investigation=InvestigationV1(
            investigation_id="inv-full",
            created_at="2026-12-30T00:00:00+00:00",
            updated_at="2026-12-30T00:00:00+00:00",
        ),
        input=input_value,
        normalized_log=NormalizedLogV1(raw_log, raw_log, 1),
        steps=(StepSpanV1(("Tests",), 1, 1, True),),
        findings=(finding,),
        evidence=(evidence,),
        repository_context=context,
        correlations=(
            CorrelationResultV1(
                correlation_id="correlation-1",
                rule_id="changed-dependency-file",
                basis="pyproject.toml changed near the failure.",
                strength=EvidenceStrength.MEDIUM,
                hypothesis="The dependency edit may be related.",
                evidence_ids=(evidence.evidence_id,),
                commit_sha="abc123",
                path="pyproject.toml",
            ),
        ),
        diagnoses=(diagnosis,),
        unknown_outcome=None,
        recommendations=(
            RecommendationV1(
                "recommendation-1", "diagnosis-1", 0, "Check dependencies."
            ),
        ),
        lifecycle=LifecycleStatusV1("completed", "diagnosed", "inconclusive"),
        verification_runs=(
            VerificationRunV1(
                verification_run_id="run-synthetic",
                status="inconclusive",
                check_name="pytest",
                command=("python", "-m", "pytest", "tests"),
                started_at="2026-12-30T00:00:01+00:00",
                finished_at="2026-12-30T00:00:02+00:00",
                exit_code=None,
                redacted_output="Synthetic store fixture; no command executed.",
            ),
        ),
    )


def test_round_trip_preserves_all_report_sections(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    report = build_full_report()
    try:
        save_report(connection, report)
        restored = load_report(connection, report.investigation.investigation_id)

        assert restored.to_dict() == report.to_dict()
        assert len(list_reports(connection)) == 1
    finally:
        connection.close()


def test_round_trip_handles_unknown_partial_and_missing_repo(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    report = build_full_report()
    report = InvestigationReportV3(
        investigation=InvestigationV1(
            "inv-unknown",
            report.investigation.created_at,
            report.investigation.updated_at,
        ),
        input=InvestigationInputV1(
            log=report.input.log,
            repository_path=None,
            metadata=RunMetadataV1(job="tests"),
        ),
        normalized_log=report.normalized_log,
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
    try:
        save_report(connection, report)
        restored = load_report(connection, "inv-unknown")

        assert restored.lifecycle.diagnosis_status == "unknown"
        assert restored.lifecycle.verification_status == "not_run"
        assert restored.repository_context.status == "not_provided"
        assert restored.input.metadata.job == "tests"
    finally:
        connection.close()


def test_delete_cascades_to_every_child_table(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    try:
        save_report(connection, build_full_report())
        assert delete_report(connection, "inv-full") is True
        assert load_report(connection, "inv-full") is None
        for table in (
            "log_inputs",
            "steps",
            "findings",
            "evidence_items",
            "evidence_findings",
            "repository_contexts",
            "repository_commits",
            "correlations",
            "correlation_evidence",
            "diagnoses",
            "diagnosis_evidence",
            "recommendations",
            "verification_runs",
        ):
            assert (
                connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
            )
    finally:
        connection.close()


def test_unknown_diagnosis_rank_follows_existing_diagnoses(tmp_path) -> None:
    from investigator.report_model import UnknownOutcomeV2

    connection = initialize(tmp_path / "investigations.db")
    report = build_full_report()
    report = replace(
        report,
        unknown_outcome=UnknownOutcomeV2(
            rule_id="unknown-v1",
            category="unknown",
            rationale="The additional outcome is retained.",
            evidence_ids=(),
            evidence_strength=EvidenceStrength.LOW,
        ),
    )
    try:
        save_report(connection, report)
        restored = load_report(connection, report.investigation.investigation_id)

        assert restored is not None
        assert restored.unknown_outcome is not None
        assert restored.diagnoses[0].rank == 1
        unknown_rank = connection.execute(
            "SELECT rank FROM diagnoses WHERE diagnosis_id = 'unknown-outcome'"
        ).fetchone()[0]
        assert unknown_rank == 2
    finally:
        connection.close()


def test_phase6_run_round_trips_as_report_v4_and_is_redacted(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    report = build_full_report()
    run = VerificationRunV2(
        verification_run_id="run-v2",
        investigation_id="inv-full",
        check_id="pytest",
        argv=("python", "-m", "pytest", "tests"),
        isolation_mode="host_opt_in",
        approval_source="flag",
        started_at="2026-12-30T00:00:01+00:00",
        finished_at="2026-12-30T00:00:02+00:00",
        duration_ms=1000,
        exit_code=0,
        status="passed",
        stdout_excerpt="TOKEN=synthetic-run-secret",
        stderr_excerpt="",
        stdout_truncated=False,
        stderr_truncated=False,
        reason_code="check_passed",
    )
    try:
        save_report(connection, report)
        save_verification_run_v2(connection, run)
        restored = load_report(connection, "inv-full")

        assert restored.to_dict()["schema_version"] == 4
        assert restored.to_dict()["lifecycle"]["verification_status"] == "passed"
        assert "synthetic-run-secret" not in str(restored.to_dict())
    finally:
        connection.close()

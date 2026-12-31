from investigator.input_model import InvestigationInputV1, LogInputV1, RunMetadataV1
from investigator.persistence.store import initialize, load_report, save_report
from investigator.report_model import (
    CommitSummaryV1,
    InvestigationReportV3,
    InvestigationV1,
    LifecycleStatusV1,
    RecommendationV1,
    RepositoryContextV1,
)
from investigator.result_model import NormalizedLogV1


def test_secret_values_are_absent_from_rows_and_database_bytes(tmp_path) -> None:
    database = tmp_path / "investigations.db"
    token = "ghp_" + "A" * 36
    private_key = (
        "-----BEGIN PRIVATE KEY-----\nsynthetic-key-material\n-----END PRIVATE KEY-----"
    )
    input_value = InvestigationInputV1(
        log=LogInputV1("stdin", None, "plain_text", "Synthetic failure log"),
        repository_path=None,
        metadata=RunMetadataV1(),
    )
    context = RepositoryContextV1(
        status="available",
        repository_path=f"C:/repo/PASSWORD={token}",
        commits=(
            CommitSummaryV1(
                commit_sha="abc123",
                short_sha="abc123",
                author_date="2026-12-29T00:00:00+00:00",
                subject=f"TOKEN={token} {private_key}",
            ),
        ),
    )
    report = InvestigationReportV3(
        investigation=InvestigationV1(
            "inv-secret",
            "2026-12-30T00:00:00+00:00",
            "2026-12-30T00:00:00+00:00",
        ),
        input=input_value,
        normalized_log=NormalizedLogV1(
            "Synthetic failure log", "Synthetic failure log", 1
        ),
        steps=(),
        findings=(),
        evidence=(),
        repository_context=context,
        correlations=(),
        diagnoses=(),
        unknown_outcome=None,
        recommendations=(
            RecommendationV1(
                "rec-1", None, 0, "Review the redacted repository metadata."
            ),
        ),
        lifecycle=LifecycleStatusV1("completed", "unknown", "not_run"),
        verification_runs=(),
    )
    connection = initialize(database)
    try:
        save_report(connection, report)
        restored = load_report(connection, report.investigation.investigation_id)
        row_text = " ".join(
            str(value) for table_row in connection.iterdump() for value in (table_row,)
        )
        file_bytes = database.read_bytes()

        assert token not in row_text
        assert private_key.encode() not in file_bytes
        assert token.encode() not in file_bytes
        assert "[REDACTED:" in restored.repository_context.repository_path
    finally:
        connection.close()

import io
import json
import sqlite3

from investigator.cli import main
from investigator.persistence.schema import (
    MIGRATION_001,
    MIGRATION_002,
    MIGRATION_003,
    apply_migration,
)
from investigator.persistence.store import (
    delete_report,
    initialize,
    load_report,
    save_report,
    save_verification_run_v2,
)
from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
    ModelHypothesisV1,
)
from investigator.report_model import (
    InvestigationReportV4,
    InvestigationReportV5,
    InvestigationReportV6,
)
from investigator.repository_model import RepositoryContextStatus, RepositoryContextV1
from investigator.verification.models import VerificationRunV2
from tests.integration.test_persistence_roundtrip import build_full_report


def _build_v6(
    investigation_id: str, reasoning: LocalModelReasoningV1
) -> InvestigationReportV6:
    from dataclasses import replace

    base_v3 = build_full_report()
    base_v3 = replace(
        base_v3,
        investigation=replace(base_v3.investigation, investigation_id=investigation_id),
        lifecycle=replace(base_v3.lifecycle, verification_status="not_run"),
        verification_runs=(),
    )
    v4 = InvestigationReportV4(base=base_v3, verification_runs_v2=())
    v5 = InvestigationReportV5(
        base=v4,
        repository_context=RepositoryContextV1(
            status=RepositoryContextStatus.NOT_PROVIDED
        ),
        correlations=(),
    )
    return InvestigationReportV6(base=v5, local_model_reasoning=reasoning)


def test_migration_003_upgrades_cleanly_to_004(tmp_path) -> None:
    db_path = tmp_path / "upgrade.db"
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        apply_migration(conn, MIGRATION_001)
        apply_migration(conn, MIGRATION_002)
        apply_migration(conn, MIGRATION_003)
    finally:
        conn.close()

    upgraded = initialize(db_path)
    try:
        versions = [
            (row["version"], row["name"])
            for row in upgraded.execute(
                "SELECT version, name FROM schema_migrations ORDER BY version"
            )
        ]
        assert versions == [
            (1, "001_initial_schema"),
            (2, "002_verification_runner_fields"),
            (3, "003_repository_context_details"),
            (4, "004_local_model_reasoning"),
        ]
        cols = {
            row["name"]
            for row in upgraded.execute("PRAGMA table_info(local_model_reasoning)")
        }
        assert "raw_prompt" not in cols
        assert "prompt" not in cols
    finally:
        upgraded.close()


def test_v6_round_trip_completed_and_fallback_and_secret_redaction(tmp_path) -> None:
    conn = initialize(tmp_path / "investigations.db")
    try:
        completed = LocalModelReasoningV1(
            enabled=True,
            status=LocalModelStatus.COMPLETED,
            model_name="qwen2:0.5b",
            endpoint="http://127.0.0.1:11434",
            context_chars=456,
            context_truncated=True,
            duration_ms=89,
            explanation="Leaked token=super-secret-model-token",
            hypotheses=(
                ModelHypothesisV1(
                    claim="Package missing password=secret-claim-pw",
                    rationale="Grounded in evidence-1",
                    evidence_ids=("evidence-1",),
                ),
            ),
            suggested_checks=("Check pyproject.toml secret=check-secret",),
            stated_limitations=("Advisory only",),
            dropped_invalid_citations_count=2,
            reason_code=None,
        )
        fallback = LocalModelReasoningV1(
            enabled=True,
            status=LocalModelStatus.UNAVAILABLE,
            model_name="qwen2:0.5b",
            endpoint="http://127.0.0.1:11434",
            context_chars=120,
            context_truncated=False,
            duration_ms=10,
            reason_code=LocalModelReasonCode.CONNECTION_FAILED,
        )
        save_report(conn, _build_v6("inv-completed", completed))
        save_report(conn, _build_v6("inv-fallback", fallback))

        restored_ok = load_report(conn, "inv-completed")
        restored_fb = load_report(conn, "inv-fallback")

        assert restored_ok.to_dict()["schema_version"] == 6
        lr_ok = restored_ok.to_dict()["local_model_reasoning"]
        assert lr_ok["status"] == "completed"
        assert lr_ok["context_truncated"] is True
        assert lr_ok["dropped_invalid_citations_count"] == 2
        assert lr_ok["hypotheses"][0]["source"] == "local_model_hypothesis"
        assert "super-secret-model-token" not in json.dumps(lr_ok)
        assert "secret-claim-pw" not in json.dumps(lr_ok)
        assert "check-secret" not in json.dumps(lr_ok)

        assert restored_fb.to_dict()["schema_version"] == 6
        lr_fb = restored_fb.to_dict()["local_model_reasoning"]
        assert lr_fb["status"] == "unavailable"
        assert lr_fb["reason_code"] == "connection_failed"

        assert delete_report(conn, "inv-completed") is True
        assert (
            conn.execute(
                "SELECT count(*) FROM local_model_reasoning "
                "WHERE investigation_id = 'inv-completed'"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM local_model_hypotheses "
                "WHERE investigation_id = 'inv-completed'"
            ).fetchone()[0]
            == 0
        )
    finally:
        conn.close()


def test_verification_run_preserves_schema_v6(tmp_path) -> None:
    conn = initialize(tmp_path / "investigations.db")
    try:
        save_report(
            conn,
            _build_v6(
                "inv-v6-verify",
                LocalModelReasoningV1(
                    enabled=False,
                    status=LocalModelStatus.DISABLED,
                    reason_code=LocalModelReasonCode.FLAG_DISABLED,
                ),
            ),
        )
        save_verification_run_v2(
            conn,
            VerificationRunV2(
                verification_run_id="run-1",
                investigation_id="inv-v6-verify",
                check_id="pytest",
                argv=("python", "-m", "pytest"),
                isolation_mode="host_opt_in",
                approval_source="flag",
                started_at="2026-12-31T00:00:00+00:00",
                finished_at="2026-12-31T00:00:01+00:00",
                duration_ms=1000,
                exit_code=0,
                status="passed",
                stdout_excerpt="ok",
                stderr_excerpt="",
                stdout_truncated=False,
                stderr_truncated=False,
                reason_code="check_passed",
            ),
        )
        restored = load_report(conn, "inv-v6-verify")
        assert restored.to_dict()["schema_version"] == 6
        assert restored.to_dict()["lifecycle"]["verification_status"] == "passed"
        assert restored.to_dict()["local_model_reasoning"]["status"] == "disabled"
    finally:
        conn.close()


def test_cli_show_round_trips_v6_and_separates_summary(tmp_path) -> None:
    db_path = tmp_path / "cli.db"
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        ["investigate", "--db-path", str(db_path)],
        stdin=io.BytesIO(b"ModuleNotFoundError: No module named 'demo'\n"),
        stdout=stdout,
        stderr=stderr,
    )
    assert code == 0
    inv_id = json.loads(stdout.getvalue())["investigation"]["investigation_id"]

    show_out = io.StringIO()
    show_err = io.StringIO()
    show_code = main(
        ["show", inv_id, "--db-path", str(db_path)],
        stdout=show_out,
        stderr=show_err,
    )
    assert show_code == 0
    payload = json.loads(show_out.getvalue())
    assert payload["schema_version"] == 6
    assert payload["local_model_reasoning"]["status"] == "disabled"
    assert "Deterministic Findings:" in show_err.getvalue()
    assert "Local Model Reasoning: disabled" in show_err.getvalue()

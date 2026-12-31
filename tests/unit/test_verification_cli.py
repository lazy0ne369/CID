import io
import json
import sqlite3

from investigator.cli import main
from investigator.verification.models import VerificationRunV2


def test_verify_noninteractive_requires_approval_flag(tmp_path, monkeypatch):
    log = tmp_path / "log.txt"
    log.write_text("ordinary output", encoding="utf-8")
    database = tmp_path / "reports.db"
    investigation_output = io.StringIO()
    assert (
        main(
            ["investigate", "--log-file", str(log), "--db-path", str(database)],
            stdin=io.BytesIO(b""),
            stdout=investigation_output,
            stderr=io.StringIO(),
        )
        == 0
    )
    investigation_id = json.loads(investigation_output.getvalue())["investigation"][
        "investigation_id"
    ]
    (tmp_path / "tests").mkdir()
    called = []
    monkeypatch.setattr(
        "investigator.cli.run_verification",
        lambda *args, **kwargs: called.append(True),
    )
    output, errors = io.StringIO(), io.StringIO()

    def no_approval(**_kwargs):
        assert "Verification plan:" in errors.getvalue()
        return None

    monkeypatch.setattr("investigator.cli.request_approval", no_approval)

    code = main(
        [
            "verify",
            investigation_id,
            "--check-id",
            "pytest",
            "--repo-path",
            str(tmp_path),
            "--db-path",
            str(database),
        ],
        stdout=output,
        stderr=errors,
    )

    assert code == 0
    assert called == []
    assert json.loads(output.getvalue())["verification_status"] == "not_run"
    assert "Verification plan:" in errors.getvalue()
    with sqlite3.connect(database) as connection:
        assert (
            connection.execute("SELECT count(*) FROM verification_runs_v2").fetchone()[
                0
            ]
            == 0
        )
        assert (
            connection.execute("SELECT schema_version FROM report_versions").fetchone()[
                0
            ]
            == 6
        )


def test_investigate_does_not_invoke_verification(tmp_path, monkeypatch):
    log = tmp_path / "log.txt"
    log.write_text("ordinary output", encoding="utf-8")
    called = []
    monkeypatch.setattr(
        "investigator.cli.run_verification",
        lambda *_args, **_kwargs: called.append(True),
    )
    assert (
        main(
            ["investigate", "--log-file", str(log), "--no-persist"],
            stdin=io.BytesIO(b""),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    assert called == []


def test_verify_missing_repository_returns_structured_error(tmp_path):
    output, errors = io.StringIO(), io.StringIO()
    code = main(
        [
            "verify",
            "missing-id",
            "--check-id",
            "pytest",
            "--db-path",
            str(tmp_path / "missing.db"),
        ],
        stdout=output,
        stderr=errors,
    )
    assert code == 3
    assert (
        json.loads(output.getvalue())["errors"][0]["code"] == "investigation_not_found"
    )


def test_host_mode_requires_approval_and_second_opt_in(tmp_path, monkeypatch):
    log = tmp_path / "log.txt"
    log.write_text("ordinary output", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    database = tmp_path / "reports.db"
    first = io.StringIO()
    assert (
        main(
            ["investigate", "--log-file", str(log), "--db-path", str(database)],
            stdin=io.BytesIO(b""),
            stdout=first,
            stderr=io.StringIO(),
        )
        == 0
    )
    investigation_id = json.loads(first.getvalue())["investigation"]["investigation_id"]
    seen = []

    def approved(plan, **kwargs):
        seen.append((plan.isolation_mode, kwargs["allow_host_execution"]))
        return VerificationRunV2(
            "run-cli",
            investigation_id,
            "pytest",
            plan.argv,
            plan.isolation_mode,
            "flag",
            "2026-12-30T00:00:01+00:00",
            "2026-12-30T00:00:02+00:00",
            1000,
            0,
            "passed",
            "passed",
            "",
            False,
            False,
            "check_passed",
        )

    monkeypatch.setattr("investigator.cli.run_verification", approved)
    output = io.StringIO()
    assert (
        main(
            [
                "verify",
                investigation_id,
                "--check-id",
                "pytest",
                "--repo-path",
                str(tmp_path),
                "--allow-host-execution",
                "--approve-execution",
                "--db-path",
                str(database),
            ],
            stdout=output,
            stderr=io.StringIO(),
        )
        == 0
    )
    assert seen == [("host_opt_in", True)]
    assert json.loads(output.getvalue())["schema_version"] == 6

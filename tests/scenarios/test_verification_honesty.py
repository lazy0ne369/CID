from unittest.mock import patch

from fastapi.testclient import TestClient

from investigator.api.app import create_app
from investigator.api.security import CLIENT_HEADER_NAME, CLIENT_HEADER_VALUE
from investigator.input_model import InvestigationInputV1, LogInputV1, RunMetadataV1
from investigator.persistence.store import (
    initialize,
    load_report,
    save_report,
    save_verification_run_v2,
)
from investigator.service import build_report
from investigator.verification.models import VerificationPlanV1
from investigator.verification.profiles import get_profile
from investigator.verification.runner import run_verification
from tests.fixtures.repositories.builders import create_pytest_project

HEADERS = {
    CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
    "Content-Type": "application/json",
}


def _plan(workspace, target: str, isolation_mode: str = "host_opt_in"):
    profile = get_profile("pytest")
    return VerificationPlanV1(
        investigation_id="honesty",
        check_id="pytest",
        workspace_path=str(workspace),
        target_path=target,
        preflight_argv=profile.preflight_argv(),
        argv=profile.argv(target),
        isolation_mode=isolation_mode,
        runtime_name=None,
    )


def test_fix_still_fails_never_claims_recovery(tmp_path) -> None:
    repo = create_pytest_project(tmp_path / "still_fails", "assert 1 == 0\n")
    calls = iter(
        [
            (0, "pytest", "", False, False, False),
            (1, "1 failed", "", False, False, False),
        ]
    )
    run = run_verification(
        _plan(repo, "tests"),
        approval_source="flag",
        allow_host_execution=True,
        executor=lambda *_a, **_kw: next(calls),
    )
    assert run.status == "failed"
    assert run.exit_code == 1
    assert run.status != "passed"


def test_fix_passes_only_after_exit_code_zero(tmp_path) -> None:
    repo = create_pytest_project(tmp_path / "passes", "assert 1 == 1\n")
    calls = iter(
        [
            (0, "pytest", "", False, False, False),
            (0, "1 passed", "", False, False, False),
        ]
    )
    run = run_verification(
        _plan(repo, "tests"),
        approval_source="flag",
        allow_host_execution=True,
        executor=lambda *_a, **_kw: next(calls),
    )
    assert run.status == "passed"
    assert run.exit_code == 0
    assert run.reason_code == "check_passed"


def test_timeout_and_missing_runtime_are_inconclusive_never_passed(tmp_path) -> None:
    repo = create_pytest_project(tmp_path / "timeout", "assert 1 == 1\n")
    timed_out = run_verification(
        _plan(repo, "tests"),
        approval_source="flag",
        allow_host_execution=True,
        executor=lambda *_a, **_kw: (None, "", "", False, False, True),
    )
    assert timed_out.status == "inconclusive"
    assert timed_out.reason_code == "timeout"

    no_runtime = run_verification(
        _plan(repo, "tests", isolation_mode="container"),
        approval_source="flag",
        allow_host_execution=False,
        runtime_available=lambda _name: False,
    )
    assert no_runtime.status == "inconclusive"
    assert no_runtime.reason_code == "container_runtime_unavailable"


def test_diagnosis_status_remains_separate_from_verification_status(tmp_path) -> None:
    db = tmp_path / "sep.db"
    conn = initialize(db)
    try:
        report = build_report(
            InvestigationInputV1(
                log=LogInputV1(
                    source="stdin",
                    source_path=None,
                    format="plain_text",
                    redacted_text="ModuleNotFoundError: No module named 'demo'\n",
                ),
                repository_path=None,
                metadata=RunMetadataV1(),
            )
        )
        save_report(conn, report)
        inv_id = report.investigation.investigation_id

        repo = create_pytest_project(tmp_path / "proj", "assert 1 == 1\n")
        calls = iter(
            [
                (0, "pytest", "", False, False, False),
                (0, "1 passed", "", False, False, False),
            ]
        )
        plan = VerificationPlanV1(
            investigation_id=inv_id,
            check_id="pytest",
            workspace_path=str(repo),
            target_path="tests",
            preflight_argv=get_profile("pytest").preflight_argv(),
            argv=get_profile("pytest").argv("tests"),
            isolation_mode="host_opt_in",
        )
        run = run_verification(
            plan,
            approval_source="flag",
            allow_host_execution=True,
            executor=lambda *_a, **_kw: next(calls),
        )
        save_verification_run_v2(conn, run)
        loaded = load_report(conn, inv_id)
        assert loaded is not None
        assert loaded.lifecycle.diagnosis_status == "diagnosed"
        assert loaded.lifecycle.verification_status == "passed"
    finally:
        conn.close()

    with patch("investigator.api.app.find_runtime", return_value=None):
        client = TestClient(create_app(db_path=db))
        resp = client.get(f"/api/v1/investigations/{inv_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["lifecycle"]["diagnosis_status"] == "diagnosed"
        assert body["lifecycle"]["verification_status"] == "passed"

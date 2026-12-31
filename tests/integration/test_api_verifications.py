from unittest.mock import patch

from fastapi.testclient import TestClient

from investigator.api.app import create_app
from investigator.api.security import CLIENT_HEADER_NAME, CLIENT_HEADER_VALUE
from investigator.verification.models import VerificationRunV2

HEADERS = {
    CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
    "Content-Type": "application/json",
}


def _create_investigation(client: TestClient, repo_path: str) -> str:
    resp = client.post(
        "/api/v1/investigations",
        headers=HEADERS,
        json={
            "log_text": "ModuleNotFoundError: No module named 'demo'\n",
            "repository_path": repo_path,
        },
    )
    assert resp.status_code == 201
    return resp.json()["investigation"]["investigation_id"]


def test_plan_dry_run_then_confirm_executes_once_and_replays_409(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    app = create_app(db_path=tmp_path / "api.db", enable_http_host_execution=True)
    client = TestClient(app)
    inv_id = _create_investigation(client, str(repo))

    with patch("investigator.api.app.run_verification") as mocked_run:
        plan_resp = client.post(
            f"/api/v1/investigations/{inv_id}/verifications/plan",
            headers=HEADERS,
            json={
                "check_id": "pytest",
                "target": "tests",
                "isolation_mode": "host_opt_in",
                "timeout_seconds": 30,
            },
        )
        assert plan_resp.status_code == 200
        mocked_run.assert_not_called()

    plan_data = plan_resp.json()
    assert plan_data["plan_id"]
    assert plan_data["plan_hash"]
    assert plan_data["expires_at"]
    assert plan_data["plan"]["check_id"] == "pytest"

    # Missing confirm_execution: true -> 400
    no_confirm = client.post(
        f"/api/v1/investigations/{inv_id}/verifications",
        headers=HEADERS,
        json={
            "plan_id": plan_data["plan_id"],
            "plan_hash": plan_data["plan_hash"],
            "confirm_execution": False,
        },
    )
    assert no_confirm.status_code == 400

    fake_run = VerificationRunV2(
        verification_run_id="run-http-1",
        investigation_id=inv_id,
        check_id="pytest",
        argv=("python", "-m", "pytest", "tests"),
        isolation_mode="host_opt_in",
        approval_source="flag",
        started_at="2026-12-31T00:00:00+00:00",
        finished_at="2026-12-31T00:00:01+00:00",
        duration_ms=1000,
        exit_code=0,
        status="passed",
        stdout_excerpt="1 passed",
        stderr_excerpt="",
        stdout_truncated=False,
        stderr_truncated=False,
        reason_code="check_passed",
    )
    with patch("investigator.api.app.run_verification", return_value=fake_run):
        exec_resp = client.post(
            f"/api/v1/investigations/{inv_id}/verifications",
            headers=HEADERS,
            json={
                "plan_id": plan_data["plan_id"],
                "plan_hash": plan_data["plan_hash"],
                "confirm_execution": True,
            },
        )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["status"] == "passed"
    assert exec_resp.json()["verification_run_id"] == "run-http-1"

    # Reusing the same single-use plan returns 409
    replay = client.post(
        f"/api/v1/investigations/{inv_id}/verifications",
        headers=HEADERS,
        json={
            "plan_id": plan_data["plan_id"],
            "plan_hash": plan_data["plan_hash"],
            "confirm_execution": True,
        },
    )
    assert replay.status_code == 409
    assert replay.json()["code"] == "plan_reused"

    # GET verification history returns persisted run
    hist = client.get(f"/api/v1/investigations/{inv_id}/verifications")
    assert hist.status_code == 200
    assert hist.json()["verification_status"] == "passed"
    assert len(hist.json()["verification_runs"]) == 1


def test_host_execution_forbidden_unless_server_flag_enabled(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    app = create_app(db_path=tmp_path / "api.db", enable_http_host_execution=False)
    client = TestClient(app)
    inv_id = _create_investigation(client, str(repo))

    resp = client.post(
        f"/api/v1/investigations/{inv_id}/verifications/plan",
        headers=HEADERS,
        json={
            "check_id": "pytest",
            "target": "tests",
            "isolation_mode": "host_opt_in",
        },
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "host_execution_disabled"


def test_disallowed_check_and_path_traversal_rejected(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    app = create_app(db_path=tmp_path / "api.db")
    client = TestClient(app)
    inv_id = _create_investigation(client, str(repo))

    bad_check = client.post(
        f"/api/v1/investigations/{inv_id}/verifications/plan",
        headers=HEADERS,
        json={"check_id": "rm -rf /", "target": "tests"},
    )
    assert bad_check.status_code == 422

    bad_target = client.post(
        f"/api/v1/investigations/{inv_id}/verifications/plan",
        headers=HEADERS,
        json={"check_id": "pytest", "target": "../outside"},
    )
    assert bad_target.status_code == 400
    assert bad_target.json()["code"] == "invalid_verification_target"

import io
import json
import socket

from fastapi.testclient import TestClient

from investigator.api.app import create_app
from investigator.api.security import CLIENT_HEADER_NAME, CLIENT_HEADER_VALUE
from investigator.cli import main
from tests.helpers.git_repo_factory import commit_all, init_repository, write_file

API_HEADERS = {
    CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
    "Content-Type": "application/json",
}


def _run_cli(argv: list[str], log: str) -> tuple[int, dict[str, object], str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        argv,
        stdin=io.BytesIO(log.encode("utf-8")),
        stdout=stdout,
        stderr=stderr,
    )
    return code, json.loads(stdout.getvalue()), stderr.getvalue()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_missing_dependency_with_manifest_change(tmp_path) -> None:
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "pyproject.toml", "[project]\nname='demo'\n")
    commit_all(repo, "update dependencies")
    db = tmp_path / "inv.db"

    code, report, summary = _run_cli(
        ["investigate", "--db-path", str(db), "--repo-path", str(repo)],
        "##[group]Tests\nModuleNotFoundError: No module named 'demo_pkg'\n"
        "##[endgroup]\n",
    )

    assert code == 0
    assert report["schema_version"] == 6
    assert report["diagnoses"][0]["category"] == "missing_dependency"
    assert report["diagnoses"][0]["rule_id"] == "INV-MISSING-DEPENDENCY-001"
    assert report["correlations"][0]["rule_id"] == "dep_manifest_change"
    assert report["correlations"][0]["relationship"] == "hypothesis"
    assert report["lifecycle"]["verification_status"] == "not_run"
    assert report["local_model_reasoning"]["status"] == "disabled"
    assert "Deterministic Findings:" in summary


def test_dependency_install_failure_conflict_and_network() -> None:
    conflict = (
        "ERROR: Could not find a version that satisfies the requirement demo==9.9\n"
        "ERROR: No matching distribution found for demo==9.9\n"
    )
    code1, r1, _ = _run_cli(["investigate", "--no-persist"], conflict)
    assert code1 == 0
    assert r1["diagnoses"][0]["category"] == "dependency_install_failure"
    assert r1["diagnoses"][0]["rule_id"] == "INV-PIP-INSTALL-001"

    network = (
        "ERROR: pip install failed fetching "
        "https://pypi.invalid/simple/demo/ HTTP 503\n"
    )
    code2, r2, _ = _run_cli(["investigate", "--no-persist"], network)
    assert code2 == 0
    assert r2["diagnoses"][0]["category"] == "dependency_install_failure"
    assert r2["diagnoses"][0]["evidence_strength"] == "medium"

    # Pip index fetch failure without repeating literal 'pip' or 'install'.
    network_fetch = (
        "ERROR: Could not fetch URL https://pypi.invalid/simple/demo/ HTTP 503\n"
    )
    code3, r3, _ = _run_cli(["investigate", "--no-persist"], network_fetch)
    assert code3 == 0
    assert r3["diagnoses"][0]["category"] == "dependency_install_failure"
    assert r3["diagnoses"][0]["rule_id"] == "INV-PIP-INSTALL-001"
    assert r3["diagnoses"][0]["evidence_strength"] == "medium"


def test_test_failure_with_modified_failing_file(tmp_path) -> None:
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "tests/test_app.py", "def test_calc():\n    assert 1 == 2\n")
    commit_all(repo, "modify failing test")

    code, report, _ = _run_cli(
        ["investigate", "--no-persist", "--repo-path", str(repo)],
        "FAILED tests/test_app.py::test_calc - AssertionError: assert 1 == 2\n",
    )

    assert code == 0
    assert report["diagnoses"][0]["category"] == "test_failure"
    assert report["correlations"][0]["rule_id"] == "failing_file_change"


def test_syntax_or_runtime_error() -> None:
    code, report, _ = _run_cli(
        ["investigate", "--no-persist"],
        'Traceback (most recent call last):\n  File "a.py", line 3\nSyntaxError: bad\n',
    )
    assert code == 0
    assert report["diagnoses"][0]["category"] == "syntax_or_runtime_error"


def test_command_exit_failure_with_weak_workflow_correlation(tmp_path) -> None:
    repo = init_repository(tmp_path / "repo")
    write_file(repo, ".github/workflows/ci.yml", "name: CI\n")
    commit_all(repo, "adjust workflow")

    code, report, _ = _run_cli(
        ["investigate", "--no-persist", "--repo-path", str(repo)],
        "##[group]Build\n##[error]Process completed with exit code 2.\n##[endgroup]\n",
    )

    assert code == 0
    assert report["diagnoses"][0]["category"] == "command_exit_failure"
    assert report["correlations"][0]["rule_id"] == "workflow_config_change"
    assert report["correlations"][0]["strength"] == "low"


def test_unknown_and_partial_and_malformed_logs() -> None:
    code_u, r_u, _ = _run_cli(["investigate", "--no-persist"], "ordinary build line\n")
    assert code_u == 0
    assert r_u["diagnoses"] == []
    assert r_u["unknown_outcome"]["category"] == "unknown"
    assert r_u["lifecycle"]["diagnosis_status"] == "insufficient_evidence"
    assert r_u["repository_context"]["status"] == "not_provided"

    malformed = "\x1b[31m##[group]Unclosed\r\npartial line without endgroup"
    code_m, r_m, _ = _run_cli(["investigate", "--no-persist"], malformed)
    assert code_m == 0
    assert r_m["lifecycle"]["investigation_status"] == "completed"


def test_oversized_log_rejected_cli_and_api(tmp_path) -> None:
    huge = "x" * 5_000_001
    code, body, _ = _run_cli(["investigate", "--no-persist"], huge)
    assert code == 2
    assert body["errors"][0]["code"] == "log_too_large"

    client = TestClient(create_app(db_path=tmp_path / "api.db"))
    resp = client.post(
        "/api/v1/investigations",
        headers=API_HEADERS,
        json={"log_text": huge},
    )
    assert resp.status_code == 413
    assert resp.json()["code"] == "log_too_large"


def test_synthetic_secrets_redacted_in_cli_sqlite_and_api(tmp_path) -> None:
    pat = "ghp_0123456789abcdefghijklmnopqrstuvwxyz01"
    bearer = "synthetic-bearer-token-value-987654"
    pw = "synthetic-db-password-4567"
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "app.py", "x = 1\n")
    commit_all(repo, f"fix password={pw}")
    db = tmp_path / "secrets.db"

    log = (
        f"Authorization: Bearer {bearer}\n"
        f"token={pat}\n"
        "ModuleNotFoundError: No module named 'demo'\n"
    )
    code, report, summary = _run_cli(
        ["investigate", "--db-path", str(db), "--repo-path", str(repo)],
        log,
    )
    assert code == 0
    raw_report = json.dumps(report)
    db_bytes = db.read_bytes()
    for secret in (pat, bearer, pw):
        assert secret not in raw_report
        assert secret not in summary
        assert secret.encode("utf-8") not in db_bytes

    client = TestClient(create_app(db_path=db))
    api_resp = client.get(
        f"/api/v1/investigations/{report['investigation']['investigation_id']}"
    )
    assert api_resp.status_code == 200
    for secret in (pat, bearer, pw):
        assert secret not in api_resp.text


def test_local_model_unavailable_fallback_preserves_diagnosis() -> None:
    port = _free_port()
    code, report, summary = _run_cli(
        [
            "investigate",
            "--no-persist",
            "--enable-local-model",
            "--ollama-model",
            "qwen2:0.5b",
            "--ollama-url",
            f"http://127.0.0.1:{port}",
            "--ollama-timeout",
            "5",
        ],
        "ModuleNotFoundError: No module named 'demo'\n",
    )
    assert code == 0
    assert report["diagnoses"][0]["category"] == "missing_dependency"
    assert report["local_model_reasoning"]["status"] in ("unavailable", "timeout")
    assert report["lifecycle"]["verification_status"] == "not_run"
    assert "Deterministic Findings:" in summary


def test_api_end_to_end_lifecycle(tmp_path) -> None:
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "tests/test_ok.py", "def test_ok():\n    assert True\n")
    commit_all(repo, "add ok test")
    client = TestClient(create_app(db_path=tmp_path / "e2e.db"))

    assert client.get("/api/v1/health").status_code == 200
    created = client.post(
        "/api/v1/investigations",
        headers=API_HEADERS,
        json={
            "log_text": "FAILED tests/test_ok.py::test_ok - AssertionError\n",
            "repository_path": str(repo),
        },
    )
    assert created.status_code == 201
    inv_id = created.json()["investigation"]["investigation_id"]
    assert client.get(f"/api/v1/investigations/{inv_id}/diagnosis").status_code == 200
    assert (
        client.delete(
            f"/api/v1/investigations/{inv_id}",
            headers={CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE},
        ).status_code
        == 204
    )

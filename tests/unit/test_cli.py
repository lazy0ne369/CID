import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path

from investigator.cli import main


def test_cli_returns_json_summary_and_zero_for_valid_partial_input(capsys):
    exit_code = main([], stdin=BytesIO(b"plain build output\n"))
    captured = capsys.readouterr()

    assert exit_code == 0
    payload = json.loads(captured.out)
    assert payload["schema_version"] == 6
    assert payload["input"]["repository_path"] is None
    assert payload["input"]["metadata"] == {
        "job": None,
        "step": None,
        "commit": None,
    }
    assert "Repository context: not_provided" in captured.err


def test_cli_returns_zero_for_valid_file_input(tmp_path, capsys):
    path = tmp_path / "build.log"
    path.write_text("ok\n", encoding="utf-8")

    exit_code = main(["--log-file", str(path)], stdin=BytesIO(b""))
    captured = capsys.readouterr()

    assert exit_code == 0
    assert json.loads(captured.out)["input"]["log"]["source"] == "file"


def test_cli_returns_structured_error_and_nonzero_for_empty_input(capsys):
    exit_code = main([], stdin=BytesIO(b""))
    captured = capsys.readouterr()

    assert exit_code == 2
    payload = json.loads(captured.out)
    assert payload == {
        "schema_version": 1,
        "errors": [
            {
                "code": "empty_log",
                "field": "log",
                "message": "Log input is empty.",
            }
        ],
    }
    assert "Input validation failed" in captured.err


def test_cli_never_writes_raw_secret_to_stdout_or_stderr(capsys):
    exit_code = main([], stdin=BytesIO(b"token=synthetic-secret-value"))
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "synthetic-secret-value" not in captured.out
    assert "synthetic-secret-value" not in captured.err


def test_cli_returns_nonzero_structured_error_for_invalid_size_limit(capsys):
    exit_code = main(["--max-log-bytes", "0"], stdin=BytesIO(b"log"))
    captured = capsys.readouterr()

    assert exit_code == 2
    payload = json.loads(captured.out)
    assert payload["errors"][0]["code"] == "invalid_size_limit"


def _run_module_cli(input_bytes: bytes) -> subprocess.CompletedProcess[bytes]:
    project_root = Path(__file__).resolve().parents[2]
    return subprocess.run(
        [sys.executable, "-m", "investigator"],
        input=input_bytes,
        capture_output=True,
        cwd=project_root,
        check=False,
    )


def test_module_cli_process_exits_zero_for_valid_partial_input():
    result = _run_module_cli(b"plain build output\n")

    assert result.returncode == 0
    assert b'"schema_version": 6' in result.stdout
    assert b"Repository context: not_provided" in result.stderr


def test_module_cli_process_exits_nonzero_for_validation_error():
    result = _run_module_cli(b"")

    assert result.returncode == 2
    assert b'"code": "empty_log"' in result.stdout
    assert b"Input validation failed" in result.stderr

import json
from io import StringIO
from pathlib import Path

from investigator.cli import main
from investigator.ingestion import load_log

FIXTURES = Path(__file__).parents[1] / "fixtures" / "logs"


def test_cli_success_uses_report_envelope_and_preserves_phase2_input(tmp_path) -> None:
    path = tmp_path / "log.txt"
    path.write_text("ordinary output\n", encoding="utf-8")
    stdout = StringIO()
    stderr = StringIO()

    code = main(["--log-file", str(path)], stdout=stdout, stderr=stderr)
    report = json.loads(stdout.getvalue())

    assert code == 0
    assert report["schema_version"] == 1
    assert report["input"] == {
        "schema_version": 1,
        "log": {
            "source": "file",
            "source_path": str(path),
            "format": "plain_text",
            "redacted_text": load_log(str(path)).redacted_text,
            "redactions": [],
        },
        "repository_path": None,
        "metadata": {"job": None, "step": None, "commit": None},
    }
    assert report["unknown_outcome"]["category"] == "unknown"
    assert "not supplied" in stderr.getvalue()


def test_cli_reports_no_raw_secret_in_json_or_summary(tmp_path) -> None:
    path = tmp_path / "log.txt"
    path.write_text("TOKEN=synthetic-secret-value-123\n", encoding="utf-8")
    stdout = StringIO()
    stderr = StringIO()

    assert main(["--log-file", str(path)], stdout=stdout, stderr=stderr) == 0
    assert "synthetic-secret-value-123" not in stdout.getvalue() + stderr.getvalue()


def test_cli_validation_error_keeps_phase2_error_exit_and_envelope() -> None:
    stdout = StringIO()
    stderr = StringIO()

    code = main(
        ["--log-file", str(FIXTURES / "empty.log")], stdout=stdout, stderr=stderr
    )

    assert code == 2
    assert set(json.loads(stdout.getvalue())) == {"schema_version", "errors"}


def test_cli_context_window_is_configurable_and_summary_reports_unknown(
    tmp_path,
) -> None:
    path = tmp_path / "log.txt"
    path.write_text("line one\nline two\nline three\n", encoding="utf-8")
    stdout = StringIO()
    stderr = StringIO()

    code = main(
        ["--log-file", str(path), "--context-lines", "0"],
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    report = json.loads(stdout.getvalue())
    assert report["unknown_outcome"]["category"] == "unknown"
    assert "Diagnosis: unknown" in stderr.getvalue()

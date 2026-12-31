import io
import json

from investigator.cli import main


def invoke(
    arguments: list[str], stdin_text: str = "synthetic log line\n"
) -> tuple[int, str, str]:
    output = io.StringIO()
    errors = io.StringIO()
    code = main(
        arguments,
        stdin=io.BytesIO(stdin_text.encode("utf-8")),
        stdout=output,
        stderr=errors,
    )
    return code, output.getvalue(), errors.getvalue()


def test_legacy_flags_dispatch_to_investigate(tmp_path) -> None:
    log_file = tmp_path / "input.log"
    log_file.write_text("synthetic log line\n", encoding="utf-8")

    code, output, summary = invoke(
        ["--log-file", str(log_file), "--job", "build", "--no-persist"]
    )

    assert code == 0
    assert json.loads(output)["schema_version"] == 6
    assert "Input accepted." in summary


def test_explicit_investigate_persists_by_default(tmp_path) -> None:
    database = tmp_path / "saved.db"

    code, output, _ = invoke(["investigate", "--db-path", str(database)])

    assert code == 0
    assert json.loads(output)["schema_version"] == 6
    assert database.exists()


def test_no_persist_creates_no_database(tmp_path) -> None:
    database = tmp_path / "stateless.db"

    code, output, _ = invoke(
        ["investigate", "--no-persist", "--db-path", str(database)]
    )

    assert code == 0
    assert json.loads(output)["schema_version"] == 6
    assert not database.exists()


def test_list_empty_and_populated_outputs_fields(tmp_path) -> None:
    database = tmp_path / "saved.db"
    code, output, _ = invoke(["list", "--db-path", str(database)])
    assert code == 0
    assert json.loads(output) == []

    assert invoke(["investigate", "--db-path", str(database)])[0] == 0
    code, output, _ = invoke(["list", "--db-path", str(database)])
    item = json.loads(output)[0]

    assert code == 0
    assert set(item) == {
        "investigation_id",
        "created_at",
        "investigation_status",
        "diagnosis_status",
        "verification_status",
        "primary_diagnosis",
        "log_format",
    }


def test_show_returns_report_and_missing_id_is_nonzero(tmp_path) -> None:
    database = tmp_path / "saved.db"
    _, created, _ = invoke(["investigate", "--db-path", str(database)])
    investigation_id = json.loads(created)["investigation"]["investigation_id"]

    code, output, _ = invoke(["show", investigation_id, "--db-path", str(database)])
    assert code == 0
    assert json.loads(output)["investigation"]["investigation_id"] == investigation_id

    code, output, _ = invoke(["show", "missing", "--db-path", str(database)])
    assert code != 0
    assert json.loads(output)["errors"][0]["code"] == "investigation_not_found"


def test_delete_cascades_and_missing_id_is_nonzero(tmp_path) -> None:
    database = tmp_path / "saved.db"
    _, created, _ = invoke(["investigate", "--db-path", str(database)])
    investigation_id = json.loads(created)["investigation"]["investigation_id"]

    code, output, _ = invoke(["delete", investigation_id, "--db-path", str(database)])
    assert code == 0
    assert json.loads(output)["deleted"] == investigation_id

    code, output, _ = invoke(["delete", investigation_id, "--db-path", str(database)])
    assert code != 0
    assert json.loads(output)["errors"][0]["code"] == "investigation_not_found"


def test_cli_json_stdout_and_summary_stderr(tmp_path) -> None:
    code, output, summary = invoke(["investigate", "--no-persist"])

    assert code == 0
    assert output.startswith("{")
    assert "Input accepted." not in output
    assert "Input accepted." in summary

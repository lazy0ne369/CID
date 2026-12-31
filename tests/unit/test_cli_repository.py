import io
import json

import pytest

from investigator.cli import main
from tests.helpers.git_repo_factory import commit_all, init_repository, write_file


def invoke(arguments: list[str], log: str) -> tuple[int, dict[str, object], str]:
    output = io.StringIO()
    summary = io.StringIO()
    code = main(
        arguments,
        stdin=io.BytesIO(log.encode()),
        stdout=output,
        stderr=summary,
    )
    return code, json.loads(output.getvalue()), summary.getvalue()


def test_cli_emits_v5_context_and_correlations_without_changing_input(tmp_path):
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "pyproject.toml", "[project]\nname='old'\n")
    commit_all(repo, "dependency manifest change")
    output = invoke(
        ["investigate", "--no-persist", "--repo-path", str(repo)],
        "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n",
    )

    assert output[0] == 0
    report = output[1]
    assert report["schema_version"] == 6
    assert report["input"]["schema_version"] == 1
    assert report["input"]["repository_path"] == str(repo)
    assert report["repository_context"]["status"] == "available"
    assert "detached" in report["repository_context"]
    assert report["correlations"][0]["relationship"] == "hypothesis"
    assert report["correlations"][0]["rule_id"] == "dep_manifest_change"


def test_cli_without_repository_reports_not_provided_and_keeps_partial_input():
    code, report, summary = invoke(
        ["investigate", "--no-persist", "--job", "tests"],
        "ordinary output\n",
    )

    assert code == 0, report
    assert report["schema_version"] == 6
    assert report["input"]["metadata"]["job"] == "tests"
    assert report["repository_context"]["status"] == "not_provided"
    assert report["correlations"] == []
    assert "Repository context: not_provided" in summary


def test_cli_with_invalid_repository_preserves_log_diagnosis(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    code, report, summary = invoke(
        ["investigate", "--no-persist", "--repo-path", str(plain)],
        "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n",
    )

    assert code == 0
    assert report["repository_context"]["status"] == "unavailable"
    assert report["repository_context"]["reason_code"] == "not_git_worktree"
    assert report["diagnoses"]
    assert "Repository context: unavailable" in summary


def test_persisted_v5_report_round_trips_repository_fields(tmp_path):
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "requirements.txt", "sample==1\n")
    commit_all(repo, "dependency manifest")
    database = tmp_path / "investigations.db"
    code, report, _ = invoke(
        ["investigate", "--db-path", str(database), "--repo-path", str(repo)],
        "ERROR: ModuleNotFoundError: No module named 'synthetic_pkg'\n",
    )
    assert code == 0, report
    output = io.StringIO()
    main(
        [
            "show",
            report["investigation"]["investigation_id"],
            "--db-path",
            str(database),
        ],
        stdout=output,
        stderr=io.StringIO(),
    )
    saved = json.loads(output.getvalue())
    assert saved["schema_version"] == 6
    assert (
        saved["repository_context"]["anchor_commit_sha"]
        == report["repository_context"]["anchor_commit_sha"]
    )
    assert saved["repository_context"]["lookback_limit"] == 10
    assert saved["correlations"] == report["correlations"]


@pytest.mark.parametrize("lookback", ["0", "101"])
def test_cli_rejects_out_of_range_git_lookback(lookback):
    with pytest.raises(SystemExit) as error:
        main(["investigate", "--git-lookback", lookback, "--no-persist"])
    assert error.value.code == 2

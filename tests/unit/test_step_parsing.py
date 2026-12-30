from pathlib import Path

from investigator.input_model import InvestigationInputV1, LogInputV1
from investigator.normalization import normalize_log
from investigator.parsing import extract_findings, parse_steps

FIXTURES = Path(__file__).parents[1] / "fixtures" / "logs"


def _log(name: str):
    text = (FIXTURES / name).read_text(encoding="utf-8")
    value = InvestigationInputV1(
        LogInputV1("file", str(FIXTURES / name), "github_actions", text)
    )
    return normalize_log(value)


def test_parses_timestamped_legacy_and_workflow_command_groups() -> None:
    steps = parse_steps(_log("github_actions_timestamped_groups.log"))

    assert [step.step_path for step in steps] == [
        ("Install dependencies",),
        ("Run tests",),
    ]
    assert all(step.closed for step in steps)


def test_unclosed_nested_groups_retain_lines_and_mark_open_span() -> None:
    log = _log("github_actions_unclosed_nested.log")
    steps = parse_steps(log)

    assert log.line_count == 4
    assert steps[-1].step_path == ("Build", "Compile")
    assert steps[-1].closed is False
    findings = extract_findings(log, steps)
    assert findings[0].step_path == ("Build", "Compile")


def test_extracts_dependency_pytest_runtime_and_exit_observations() -> None:
    findings = extract_findings(_log("pip_resolution_conflict.log"), ())

    assert any("ResolutionImpossible" in finding.message for finding in findings)

    findings = extract_findings(_log("pytest_failure.log"), ())
    assert any(
        finding.test_id == "tests/test_api.py::test_create" for finding in findings
    )
    assert any(finding.kind.value == "pytest_summary" for finding in findings)

    findings = extract_findings(_log("python_syntax_runtime.log"), ())
    assert any(finding.kind.value == "python_error" for finding in findings)

    findings = extract_findings(_log("generic_exit_failure.log"), ())
    assert any(finding.exit_code == 7 for finding in findings)


def test_marker_free_unknown_log_and_unmatched_end_marker_are_tolerated() -> None:
    log = _log("unknown_plain_text.log")
    assert parse_steps(log) == ()
    assert all(finding.step_path is None for finding in extract_findings(log, ()))

    malformed = normalize_log(
        InvestigationInputV1(
            LogInputV1("stdin", None, "plain_text", "::endgroup::\nordinary line")
        )
    )
    assert parse_steps(malformed) == ()

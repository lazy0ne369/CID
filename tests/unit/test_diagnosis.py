from investigator.diagnosis import diagnose
from investigator.evidence import collect_evidence
from investigator.input_model import InvestigationInputV1, LogInputV1
from investigator.normalization import normalize_log
from investigator.parsing import extract_findings, parse_steps


def _diagnose(text: str):
    log = normalize_log(
        InvestigationInputV1(LogInputV1("stdin", None, "plain_text", text))
    )
    steps = parse_steps(log)
    findings = extract_findings(log, steps)
    evidence = collect_evidence(log, findings, steps)
    return findings, evidence, diagnose(findings, evidence)


def test_specific_dependency_rule_outranks_test_and_exit_symptoms() -> None:
    findings, evidence, report = _diagnose(
        "ModuleNotFoundError: No module named 'yaml'\n"
        "FAILED tests/test_api.py::test_create\nProcess completed with exit code 1"
    )

    assert report.diagnoses[0].category.value == "missing_dependency"
    assert report.diagnoses[0].rule_id == "INV-MISSING-DEPENDENCY-001"
    assert report.diagnoses[0].evidence_ids
    assert all(item.finding_ids for item in evidence)
    assert findings


def test_install_failure_is_not_called_python_runtime_failure() -> None:
    _findings, _evidence, report = _diagnose(
        "ERROR: Could not build wheels for sample-project\n"
        'File "build_backend.py", line 3, in build\n'
        "SyntaxError: invalid syntax"
    )

    assert report.diagnoses[0].category.value == "dependency_install_failure"


def test_install_network_signal_uses_medium_evidence_strength() -> None:
    _findings, _evidence, report = _diagnose(
        "pip install failed after HTTP 503 from the package index"
    )

    assert report.diagnoses[0].evidence_strength.value == "medium"


def test_pip_fetch_url_http_error_without_pip_keyword_classifies_medium() -> None:
    _findings, _evidence, report = _diagnose(
        "ERROR: Could not fetch URL https://pypi.invalid/simple/demo/ HTTP 503\n"
    )

    assert report.diagnoses
    assert report.diagnoses[0].category.value == "dependency_install_failure"
    assert report.diagnoses[0].rule_id == "INV-PIP-INSTALL-001"
    assert report.diagnoses[0].evidence_strength.value == "medium"


def test_unrelated_url_or_exit_lines_do_not_false_positive_as_install_failure() -> None:
    _f1, _e1, r_unknown = _diagnose(
        "Downloading artifact note: fetch URL mentioned without error\n"
    )
    assert r_unknown.diagnoses == ()
    assert r_unknown.unknown_outcome is not None
    assert r_unknown.unknown_outcome.category.value == "unknown"

    _f2, _e2, r_exit = _diagnose(
        "curl step failed; Process completed with exit code 22\n"
    )
    assert r_exit.diagnoses[0].category.value == "command_exit_failure"


def test_each_primary_category_and_explicit_unknown_are_deterministic() -> None:
    cases = {
        "ERROR: No matching distribution found for sample-package": (
            "dependency_install_failure"
        ),
        "SyntaxError: invalid syntax": "syntax_or_runtime_error",
        "FAILED tests/test_unit.py::test_bad": "test_failure",
        "Process completed with exit code 9": "command_exit_failure",
        "ordinary informational output": "unknown",
    }

    for text, category in cases.items():
        _findings, _evidence, report = _diagnose(text)
        actual = (
            report.diagnoses[0].category.value
            if report.diagnoses
            else report.unknown_outcome.category.value
        )
        assert actual == category

"""Standalone zero-cost evaluation runner for deterministic failure classification.

Usage:
    python examples/run_evaluation.py          # write examples/evaluation_report.json
    python examples/run_evaluation.py --check  # verify committed report matches output
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from investigator.ingestion import DEFAULT_MAX_LOG_BYTES, load_log  # noqa: E402
from investigator.input_model import InvestigationInputV1, RunMetadataV1  # noqa: E402
from investigator.service import build_report  # noqa: E402

REPORT_PATH = Path(__file__).resolve().parent / "evaluation_report.json"


@dataclass(frozen=True, slots=True)
class EvalScenario:
    scenario_id: str
    log_text: str
    expected_category: str
    is_failure: bool
    note: str = ""


CATALOG: tuple[EvalScenario, ...] = (
    EvalScenario(
        scenario_id="missing_dependency_import",
        log_text=(
            "##[group]Run tests\n"
            "ModuleNotFoundError: No module named 'sample_missing_pkg'\n"
            "##[error]Process completed with exit code 1.\n"
            "##[endgroup]\n"
        ),
        expected_category="missing_dependency",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="dependency_install_conflict",
        log_text=(
            "##[group]Install dependencies\n"
            "ERROR: Could not find a version that satisfies the requirement demo==9.9\n"
            "ERROR: No matching distribution found for demo==9.9\n"
            "##[error]Process completed with exit code 1.\n"
            "##[endgroup]\n"
        ),
        expected_category="dependency_install_failure",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="dependency_install_network",
        log_text=(
            "WARNING: Retrying (Retry(total=1)) after connection broken: "
            "NewConnectionError network error\n"
            "ERROR: Could not fetch URL https://pypi.invalid/simple/demo/ HTTP 503\n"
        ),
        expected_category="dependency_install_failure",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="pytest_test_failure",
        log_text=(
            "##[group]Run pytest\n"
            "FAILED tests/test_app.py::test_calc - AssertionError: assert 2 == 3\n"
            "1 failed, 4 passed in 0.12s\n"
            "##[error]Process completed with exit code 1.\n"
            "##[endgroup]\n"
        ),
        expected_category="test_failure",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="python_syntax_error",
        log_text=(
            "Traceback (most recent call last):\n"
            '  File "src/app.py", line 12, in <module>\n'
            "SyntaxError: invalid syntax\n"
        ),
        expected_category="syntax_or_runtime_error",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="python_runtime_key_error",
        log_text=(
            "Traceback (most recent call last):\n"
            '  File "src/worker.py", line 8, in run\n'
            "KeyError: 'missing_key'\n"
        ),
        expected_category="syntax_or_runtime_error",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="generic_command_exit",
        log_text=(
            "##[group]Build\n"
            "Running custom step...\n"
            "##[error]Process completed with exit code 2.\n"
            "##[endgroup]\n"
        ),
        expected_category="command_exit_failure",
        is_failure=True,
    ),
    EvalScenario(
        scenario_id="non_python_build_error_limitation",
        log_text=(
            "##[group]Compile frontend\n"
            "error TS2322: Type 'string' is not assignable to type 'number'.\n"
            "##[error]Process completed with exit code 2.\n"
            "##[endgroup]\n"
        ),
        expected_category="command_exit_failure",
        is_failure=True,
        note=(
            "TypeScript compiler errors fall back to command_exit_failure because "
            "MVP deterministic rules are Python-first."
        ),
    ),
    EvalScenario(
        scenario_id="unknown_ordinary_output",
        log_text=(
            "Starting job...\n"
            "Cache restored successfully.\n"
            "Finished housekeeping task.\n"
        ),
        expected_category="unknown",
        is_failure=False,
    ),
    EvalScenario(
        scenario_id="unknown_truncated_banner",
        log_text=(
            "##[group]Run step\n"
            "partial output cut off before any error marker\n"
        ),
        expected_category="unknown",
        is_failure=False,
    ),
)


def evaluate_catalog() -> dict[str, object]:
    rows: list[dict[str, object]] = []
    correct = 0
    false_positives = 0
    false_negatives = 0
    unknown_expected = 0
    unknown_actual = 0

    with tempfile.TemporaryDirectory():
        for scenario in CATALOG:
            log = load_log(
                None,
                DEFAULT_MAX_LOG_BYTES,
                io.BytesIO(scenario.log_text.encode("utf-8")),
            )
            report = build_report(
                InvestigationInputV1(
                    log=log, repository_path=None, metadata=RunMetadataV1()
                ),
                context_lines=2,
            )
            if report.diagnoses:
                actual_category = report.diagnoses[0].category.value
                primary_rule_id = report.diagnoses[0].rule_id
            elif report.unknown_outcome is not None:
                actual_category = report.unknown_outcome.category
                primary_rule_id = report.unknown_outcome.rule_id
            else:
                actual_category = "unknown"
                primary_rule_id = None

            if not scenario.is_failure:
                unknown_expected += 1
            if actual_category == "unknown":
                unknown_actual += 1

            is_correct = actual_category == scenario.expected_category
            if is_correct:
                correct += 1
                outcome = "unknown_expected" if not scenario.is_failure else "correct"
            elif not scenario.is_failure and actual_category != "unknown":
                false_positives += 1
                outcome = "false_positive"
            else:
                false_negatives += 1
                outcome = "false_negative"

            rows.append(
                {
                    "scenario_id": scenario.scenario_id,
                    "expected_category": scenario.expected_category,
                    "actual_category": actual_category,
                    "primary_rule_id": primary_rule_id,
                    "correlation_rule_id": (
                        report.correlations[0].rule_id if report.correlations else None
                    ),
                    "verification_status": report.lifecycle.verification_status,
                    "outcome": outcome,
                    "note": scenario.note or None,
                }
            )

    total = len(CATALOG)
    return {
        "schema_version": 1,
        "summary": {
            "total_scenarios": total,
            "labeled_failure_scenarios": total - unknown_expected,
            "expected_unknown_scenarios": unknown_expected,
            "actual_unknown_outcomes": unknown_actual,
            "correct_count": correct,
            "correct_rate": round(correct / total, 4) if total else 0.0,
            "false_positive_count": false_positives,
            "false_positive_rate": (
                round(false_positives / unknown_expected, 4)
                if unknown_expected
                else 0.0
            ),
            "false_negative_count": false_negatives,
            "false_negative_rate": (
                round(false_negatives / (total - unknown_expected), 4)
                if (total - unknown_expected)
                else 0.0
            ),
        },
        "scenarios": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify committed examples/evaluation_report.json matches fresh run",
    )
    args = parser.parse_args(argv)
    rendered = json.dumps(evaluate_catalog(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not REPORT_PATH.exists():
            sys.stderr.write(f"Missing {REPORT_PATH}\n")
            return 1
        existing = REPORT_PATH.read_text(encoding="utf-8")
        if existing != rendered:
            sys.stderr.write(
                "evaluation_report.json is out of date; re-run without --check\n"
            )
            return 1
        return 0
    REPORT_PATH.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

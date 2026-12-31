import json
from pathlib import Path

from examples.run_evaluation import REPORT_PATH, evaluate_catalog


def test_committed_evaluation_report_matches_fresh_run() -> None:
    fresh = evaluate_catalog()
    assert Path(REPORT_PATH).exists(), "examples/evaluation_report.json must exist"
    committed = json.loads(Path(REPORT_PATH).read_text(encoding="utf-8"))
    assert committed == fresh
    assert committed["summary"]["total_scenarios"] == 10
    assert committed["summary"]["expected_unknown_scenarios"] == 2
    assert committed["summary"]["false_positive_count"] == 0
    assert committed["summary"]["false_negative_count"] == 0
    assert committed["summary"]["correct_count"] == 10

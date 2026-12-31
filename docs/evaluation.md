# Deterministic Classification Evaluation

Generated deterministically by [run_evaluation.py](../examples/run_evaluation.py) into [evaluation_report.json](../examples/evaluation_report.json).

## Reproducing

```powershell
python examples/run_evaluation.py          # regenerate evaluation_report.json
python examples/run_evaluation.py --check  # verify committed report matches fresh run
```

## Exact Summary Metrics

| Metric | v0.1.0 Baseline | Current | Rate (Current) |
| --- | --- | --- | --- |
| Total scenarios | 10 | 10 | — |
| Labeled failure scenarios | 8 | 8 | — |
| Expected `unknown` scenarios | 2 | 2 | — |
| Actual `unknown` outcomes | 3 | 2 | 20.0% (2 true unknowns) |
| Correct classifications | 9 / 10 (90.0%) | **10 / 10** | **100.0%** |
| False positives (non-failure → failure category) | 0 / 2 (0.0%) | **0 / 2** | **0.0%** |
| False negatives (failure → `unknown` / wrong category) | 1 / 8 (12.5%) | **0 / 8** | **0.0%** |

## Scenario-by-Scenario Results

| Scenario ID | Expected | Actual | Primary Rule | Verification | Outcome |
| --- | --- | --- | --- | --- | --- |
| `missing_dependency_import` | `missing_dependency` | `missing_dependency` | `INV-MISSING-DEPENDENCY-001` | `not_run` | `correct` |
| `dependency_install_conflict` | `dependency_install_failure` | `dependency_install_failure` | `INV-PIP-INSTALL-001` | `not_run` | `correct` |
| `dependency_install_network` | `dependency_install_failure` | `dependency_install_failure` | `INV-PIP-INSTALL-001` | `not_run` | `correct` *(fixed post-v0.1.0; `medium` strength)* |
| `pytest_test_failure` | `test_failure` | `test_failure` | `INV-PYTEST-FAILURE-001` | `not_run` | `correct` |
| `python_syntax_error` | `syntax_or_runtime_error` | `syntax_or_runtime_error` | `INV-PYTHON-RUNTIME-001` | `not_run` | `correct` |
| `python_runtime_key_error` | `syntax_or_runtime_error` | `syntax_or_runtime_error` | `INV-PYTHON-RUNTIME-001` | `not_run` | `correct` |
| `generic_command_exit` | `command_exit_failure` | `command_exit_failure` | `INV-COMMAND-EXIT-001` | `not_run` | `correct` |
| `non_python_build_error_limitation` | `command_exit_failure` | `command_exit_failure` | `INV-COMMAND-EXIT-001` | `not_run` | `correct` *(limitation)* |
| `unknown_ordinary_output` | `unknown` | `unknown` | `INV-UNKNOWN-001` | `not_run` | `unknown_expected` |
| `unknown_truncated_banner` | `unknown` | `unknown` | `INV-UNKNOWN-001` | `not_run` | `unknown_expected` |

## Analysis of Observed Limitations

1. **Fixed post-v0.1.0 (`dependency_install_network`):** In `v0.1.0`, `ERROR: Could not fetch URL https://pypi.invalid/simple/demo/ HTTP 503` returned `unknown` (`INV-UNKNOWN-001`) because `investigator/parsing.py` required literal `pip` or `install` on the same line as `HTTP`/`network`. Adding `Could not fetch URL.*(?:/simple/|HTTP|network|connection)` fixes this exact pip index-fetch pattern with `medium` evidence strength and zero false positives on the negative unit tests and `unknown` scenarios.
2. **Non-Python errors (`non_python_build_error_limitation`):** TypeScript (`TS2322`) and similar non-Python diagnostics are not parsed specifically; they fall back to `command_exit_failure` when a non-zero exit marker is present (or `unknown` if absent).
3. **Small synthetic benchmark:** This 10-scenario catalog is a deterministic regression benchmark, **not** a statistically representative sample of real-world CI logs. Real-world accuracy on messy multi-language logs will be lower.
4. **No verification claim from diagnosis:** Every row above keeps `verification_status: not_run`. See `tests/scenarios/test_verification_honesty.py` for passing, still-failing, timeout, and missing-runtime verification checks.

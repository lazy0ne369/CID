# Phase 9 Execution Plan — End-to-End Demonstration & Hardening

**Status:** Draft — awaiting user approval before creating scenario, demo, or documentation files.
**Date:** 2026-12-31
**Spec Authority:** `PROJECT_SPEC.md` (Goals 1–6, Open Items #22 License & #23 Versioning)

---

## 1. Controlled End-to-End Scenarios (`tests/scenarios/`)

All repositories and logs are generated dynamically under `tmp_path` via helpers (`tests/helpers/git_repo_factory.py` + `tests/fixtures/repositories/builders.py` + `tests/fixtures/logs/*.log`) — **zero nested `.git` directories, zero real secrets**.

### Scenario Matrix (`tests/scenarios/test_e2e_scenarios.py` + `tests/scenarios/catalog.py`)
1. `missing_dependency_with_manifest` — `ModuleNotFoundError` log + temp Git repo modifying `pyproject.toml` → expects `missing_dependency` (`INV-MISSING-DEPENDENCY-001`), correlation `dep_manifest_change`, `verification_status: not_run`, `local_model_reasoning.status: disabled`.
2. `dependency_install_failure` — pip resolution conflict log → expects `dependency_install_failure` (`INV-PIP-INSTALL-001`).
3. `dependency_install_network_failure` — pip network/HTTP install error → expects `dependency_install_failure` (`INV-PIP-INSTALL-001`) with `medium` strength.
4. `test_failure_with_modified_file` — pytest failure citing `tests/test_app.py::test_calc` + temp Git repo modifying `tests/test_app.py` → expects `test_failure` (`INV-PYTEST-FAILURE-001`), correlation `failing_file_change`.
5. `syntax_or_runtime_error` — Python `SyntaxError` / traceback log → expects `syntax_or_runtime_error` (`INV-PYTHON-RUNTIME-001`).
6. `command_exit_failure_with_workflow` — generic non-zero exit log + temp Git repo modifying `.github/workflows/ci.yml` → expects `command_exit_failure` (`INV-COMMAND-EXIT-001`), weak correlation `workflow_config_change` (`strength: low`).
7. `unknown_insufficient_evidence` — ordinary non-error plain-text log → expects `unknown` (`INV-UNKNOWN-001`), `diagnosis_status: insufficient_evidence`.
8. `partial_missing_repo_metadata` — failing log with no `--repo-path`, no job/step/commit → expects valid diagnosis, `repository_context.status: not_provided`, `correlations: []`.
9. `malformed_truncated_log` — unclosed/truncated/ANSI/CRLF log → expects graceful parsing with zero crashes and preserved line alignment.
10. `oversized_log_rejected` — > 5,000,000-byte payload → expects CLI exit `2` (`log_too_large`) and FastAPI `413` (`log_too_large`).
11. `synthetic_secrets_redacted` — synthetic GitHub PAT, Bearer header, AWS key, and `password=` embedded in both log AND Git commit message → verifies zero raw secret substrings survive in CLI stdout/stderr, SQLite rows/raw file bytes, FastAPI JSON, or exported report.
12. `local_model_fallback_unavailable` — `--enable-local-model` pointing at an unbound loopback port with `qwen2:0.5b` → expects `local_model_reasoning.status: unavailable` (`connection_failed`), deterministic diagnosis preserved identically.
13. `api_end_to_end_contract` — exercises FastAPI `health`, `POST /api/v1/investigations`, `GET` detail/diagnosis, two-step `verifications/plan` → `verifications` execute, and `DELETE` cascade via `TestClient`.

### Verification Honesty Scenarios (`tests/scenarios/test_verification_honesty.py`)
1. `fix_still_fails` — controlled repo with failing test (`assert 1 == 0`) → `verification_status: failed` (never reports recovery), `diagnosis_status` remains strictly separate (`diagnosed`).
2. `fix_passes_exit_zero` — controlled repo with passing test (`assert 1 == 1`) → `verification_status: passed` **only** after exit code `0`.
3. `inconclusive_timeout` — mocked executor timeout → `verification_status: inconclusive` (`reason_code: timeout`, never `passed`).
4. `inconclusive_runtime_unavailable` — container mode with no runtime → `verification_status: inconclusive` (`reason_code: container_runtime_unavailable`, never `passed`).
5. Also asserts `diagnosis_status` and `verification_status` remain strictly separate across CLI output and FastAPI responses.

---

## 2. Classification Evaluation & Honest Limitations

- Create repeatable evaluation script `examples/run_evaluation.py` (stdlib-only, zero-cost, runs the labeled scenario catalog from `tests/scenarios/catalog.py` or a self-contained catalog module under `examples/`? Better: import `investigator` directly with sanitized inline/fixture logs so `examples/run_evaluation.py` runs standalone without importing `tests/`!).
- Output:
  - `examples/evaluation_report.json` — deterministic JSON recording each scenario's `scenario_id`, `expected_category`, `actual_category`, `primary_rule_id`, `correlation_rule_id`, `verification_status`, and `outcome` (`correct`, `false_positive`, `false_negative`, `unknown_expected`).
  - `docs/evaluation.md` — Markdown summary table + exact counts and rates:
    - Total scenarios, labeled failure scenarios, expected-unknown scenarios
    - Correct classifications (count + %)
    - False positives (non-failure / unknown misclassified as a failure category)
    - False negatives (known failure misclassified as `unknown` or wrong category)
    - Unknown / insufficient-evidence outcomes (expected vs actual)
    - Concrete edge cases, known limitations (Python-first rules, regex redaction limits, no cross-file AST/blame, CPU-only tight-RAM local model limits, absent Docker/Podman/Semgrep locally).
- Add `tests/scenarios/test_evaluation_accuracy.py` verifying the evaluation runner matches the committed `examples/evaluation_report.json` and meets deterministic expectations without exaggerating accuracy (explicitly includes at least one documented edge-case/limitation note such as non-Python build errors falling back to `command_exit_failure` or `unknown`).

---

## 3. Sanitized Demo Artifacts & Documentation Updates

- `examples/sample_github_actions_failure.log` — small sanitized GitHub Actions log with synthetic markers (zero real secrets) for one-command CLI/UI demos.
- `examples/run_evaluation.py` — reproducible evaluation script generating `examples/evaluation_report.json`.
- `examples/evaluation_report.json` — committed output of the evaluation run.
- `docs/architecture.md` — logical flow diagram (Mermaid), module map, report schema evolution (`v1`→`v6`), SQLite migrations (`001`–`004`), optional FastAPI/React layers, and exact verified tool versions.
- `docs/safety_and_limitations.md` — threat model, trust boundaries (untrusted logs/commits/model output), secret redaction scope & gaps, subprocess allowlist & container isolation limits, loopback-only FastAPI/Ollama SSRF safeguards, prompt-injection framing, and honest limitations / out-of-scope items.
- `docs/evaluation.md` — full evaluation table, metric definitions, exact counts/rates, false positives/negatives/unknowns analysis, and reproduction command.
- `README.md` — updated with complete zero-cost demo instructions (CLI, optional FastAPI + React UI, optional local Ollama notes), exact verified local tool versions, links to `docs/`, and an honest release/demo checklist.

---

## 4. CI Free-Tier Alignment & Security Hardening

- Audit `.github/workflows/ci.yml`:
  - Confirm `runs-on: ubuntu-24.04` (standard free public-repo runner, no larger paid runners), `permissions: contents: read`, no required secrets/paid tokens.
  - Add an optional non-blocking (`continue-on-error: true` or separate optional job) `ubuntu-26.04` compatibility check? Wait — `ubuntu-26.04` is a future/optional target; let's check via GitHub Actions docs or add a cleanly commented/experimental `compatibility` matrix job with `continue-on-error: true` (or `workflow_dispatch` so PR checks stay stable and fast on `ubuntu-24.04`). Let's check exact recommendation in Step 3.
- Full security & zero-cost audit:
  - Tracked/staged file scan for stray `.env`, `.db`/`.sqlite`, nested `.git`, real-secret patterns, hardcoded remote endpoints, `shell=True`, `0.0.0.0`, paid SDKs, Redis, PostHog.
  - Verify `pyproject.toml` core CLI dependencies remain zero-cost and free of web/LLM deps; verify `frontend/package.json` has zero paid/telemetry deps.
  - Run `semgrep` if installed (currently NOT FOUND — will report clearly as skipped).

---

## 5. Planned Automated Checks (Step 4)

- `ruff check .`
- `ruff format --check .` (note: will check if formatting differs on legacy files before modifying unrelated files!)
- `pytest` (full unit + integration + scenario suites)
- `frontend/`: `npm run typecheck`, `npm test`, `npm run build`
- `python examples/run_evaluation.py --check` (or verify JSON matches)
- `git diff --check`
- Tracked/staged secret & artifact scan
- Explicitly report skipped checks: Docker/Podman container integration tests, Semgrep, live Ollama smoke test.

---

## 6. Open Metadata Decisions (Approval Required — Not Invented)

- **License (`PROJECT_SPEC.md` #22):** `OPEN`. Candidates: **`MIT`** (permissive, portfolio-friendly) or **`Apache-2.0`** (explicit patent grant). No `LICENSE` file will be created until you decide.
- **Versioning (`PROJECT_SPEC.md` #23):** `OPEN`. Candidate: **SemVer (`0.1.0`)**, with optional initial tag **`v0.1.0`**. No Git tag will be created until you decide.
- **Commit / Push:** Will stop after Step 5 and present a chronological commit plan targeting `https://github.com/lazy0ne369/CID.git` without committing, tagging, or pushing until approved.

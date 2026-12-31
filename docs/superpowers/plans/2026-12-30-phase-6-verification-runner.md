# Phase 6 Verification Runner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add an explicit, allowlisted, approval-gated verification runner with fail-closed container isolation and truthful persisted outcomes.

**Architecture:** Build `VerificationPlanV1` only from immutable `CheckProfileV1` entries; never parse a shell string. Require user approval before preflight or check execution. Prefer an available local Docker/Podman image with network disabled, read-only workspace, non-root execution, resource bounds, capped output, and a wall timeout. Persist each approved attempt through Phase 5's SQLite store and keep verification separate from diagnosis.

**Tech Stack:** Python 3.13.12 stdlib (`subprocess`, `pathlib`, `dataclasses`, `sqlite3`, `signal`, `threading`, `json`, `datetime`), pytest 9.1.1, Ruff 0.17.8, optional local Docker Engine or Podman.

**Spec:** `PROJECT_SPEC.md`, FR-06, FR-07, FR-09, Phase 6 Approved Decisions, and section 5.

## Global Constraints

- Zero additional runtime dependencies; do not install container runtimes or pull images.
- Only `pytest` and `ruff` structured profiles are allowed; use argv arrays and `shell=False`.
- Never source argv or approval from logs, repository files, commit text, or model output.
- Container mode is the default; fail closed when the runtime or local image is missing.
- Host execution requires explicit `--allow-host-execution` and still requires approval.
- Never run a check during `investigate`; only explicit `verify <id>` may request it.
- No test or check may claim recovery unless that exact check ran and exited 0.
- Keep fixture repositories temporary; do not commit nested `.git` directories.
- Use strict red-green-refactor TDD. Do not write code or tests until this plan is approved.

## Prerequisite: Phase 5 Complete

Phase 5 is implemented and verified. Its normalized `verification_runs`
table is present with `command_json`, `redacted_output`, timestamps, exit
code, status, and the investigation foreign key. Migration 002 below
replaces that table only when it contains no rows, preserving Phase 5
migration 001 as immutable. The Phase 6 schema v4 decision is recorded in
`PROJECT_SPEC.md` and approved with this plan.

## Exact Proposed Models

- `CheckProfileV1(check_id: Literal['pytest','ruff'], display_name: str, preflight_argv: tuple[str,...], container_argv_prefix: tuple[str,...], host_argv_prefix: tuple[str,...], target_default: str)`.
- `VerificationPlanV1(investigation_id: str, check_id: Literal['pytest','ruff'], workspace_path: str, target_path: str, preflight_argv: tuple[str,...], argv: tuple[str,...], isolation_mode: Literal['container','host_opt_in'], runtime_name: Literal['docker','podman'] | None, image_ref: str | None, network_mode: Literal['none'], workspace_read_only: bool, root_read_only: bool, tmpfs_path: str, tmpfs_size_bytes: int, cap_drop: tuple[str,...], no_new_privileges: bool, user: str, memory_bytes: int, cpus: float, pids_limit: int, output_limit_bytes_per_stream: int, timeout_seconds: int)`.
- `VerificationRunV2(verification_run_id: str, investigation_id: str, check_id: Literal['pytest','ruff'], argv: tuple[str,...], isolation_mode: Literal['container','host_opt_in'], approval_source: Literal['interactive','flag'], started_at: str, finished_at: str, duration_ms: int, exit_code: int | None, status: Literal['passed','failed','inconclusive'], stdout_excerpt: str, stderr_excerpt: str, stdout_truncated: bool, stderr_truncated: bool, reason_code: str)`.

All dataclasses are frozen and slotted. Timestamps are UTC ISO-8601. No run object is constructed for an approval decline or for missing approval; those cases leave the investigation at `not_run` and add no run row.

## Exact Allowlist and Command Construction

| `check_id` | Preflight argv in container | Check argv in container | Target default |
| --- | --- | --- | --- |
| `pytest` | `python -m pytest --version` | `python -m pytest -p no:cacheprovider <target>` | `tests` |
| `ruff` | `python -m ruff --version` | `python -m ruff check <target>` | `.` |

For host opt-in only, replace the leading `python` with `sys.executable`; keep all remaining argv items fixed. A missing preflight dependency maps to `check_dependency_missing`, not a failing user test. Do not accept an executable, args list, shell string, environment overlay, or image entrypoint from the target repository.

Target validation accepts no target (use the profile default), `.` for the repository root, or a non-absolute relative path. Reject any `..` component, NUL/newline, shell metacharacters (`; | & $ < > \\` ` quotes and command substitutions), and a resolved path outside the resolved workspace, including a symlink escape. Require the target to exist. The verified workspace comes from explicit `--repo-path` or the saved Phase 2 repository path; if neither is present, return `repository_path_missing` without executing.

## Exact Container Plan

`verify <id>` defaults to container mode. `--image IMAGE` must name an image already present locally; preflight with `<runtime> image inspect IMAGE`, never pull. A missing image maps to `container_image_missing`. No default public image is pulled, and the image must provide the selected Python module (`pytest` or `ruff`) or preflight maps to `check_dependency_missing`.

The generated run argv uses only shared Docker/Podman flags and fixed values:

```text
<runtime> run --rm --name cid-verify-<uuid> --pull=never
  --network=none --read-only --user=65534:65534
  --cap-drop=ALL --security-opt=no-new-privileges=true
  --memory=512m --cpus=1.0 --pids-limit=128
  --tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m
  --mount=type=bind,src=<resolved workspace>,dst=/workspace,readonly
  --workdir=/workspace --env=PYTHONDONTWRITEBYTECODE=1
  <validated local image> <profile argv...>
```

The workspace and root filesystems are read-only; `/tmp` is the only writable filesystem and is bounded to 64 MB. Do not mount a runtime socket, credentials, or any other host path. Resource limits are fixed at 512 MB RAM, 1 CPU, and 128 PIDs. Output capture is capped at 1,000,000 bytes per stream. Timeout defaults to 60 seconds and accepts 1–300 seconds. On timeout, kill and remove the uniquely named container using fixed argv cleanup calls, then return `inconclusive/timeout`.

Docker and Podman use the same planned options: `--pull=never`, `--network=none`, `--read-only`, `--user`, `--cap-drop`, `--security-opt`, `--memory`, `--cpus`, `--pids-limit`, `--tmpfs`, and read-only bind `--mount`. Context7 checked the documented forms in the [Docker CLI run reference](https://docs.docker.com/reference/cli/docker/container/run/) and [Podman run manual](https://docs.podman.io/en/latest/markdown/podman-run.1.html). If a runtime version rejects a required safety flag, fail closed as `inconclusive/sandbox_error`; never retry with weaker options.

## Approval and Outcome Contract

1. Build the immutable plan and print check ID, preflight argv, check argv, workspace, target, runtime/image, host/container mode, network/filesystem settings, resource limits, output cap, and timeout.
2. If stdin is interactive, prompt `Run this verification? [y/N] `; only case-insensitive `y` proceeds. Decline returns `not_run` without a run row. `--approve-execution` does not bypass an interactive prompt.
3. If stdin is non-interactive, execute only when `--approve-execution` is present. Otherwise return `not_run` without a run row.
4. Host mode additionally requires `--allow-host-execution`; in non-interactive mode both flags are required. Never auto-select host mode because a container is missing.
5. After approval, runtime/image preflight and check execution are part of one recorded attempt. Persist all output only after secret redaction.

| Outcome | `verification_status` | `reason_code` |
| --- | --- | --- |
| Executed selected check exits 0 | `passed` | `check_passed` |
| Executed selected check exits nonzero | `failed` | `check_failed` |
| Wall timeout; process/container is terminated | `inconclusive` | `timeout` |
| Neither runtime can be executed/reached | `inconclusive` | `container_runtime_unavailable` |
| Local image absent | `inconclusive` | `container_image_missing` |
| Profile preflight module absent | `inconclusive` | `check_dependency_missing` |
| Required sandbox option fails or isolation cannot be established | `inconclusive` | `sandbox_error` |
| Runner cannot start/capture/record safely | `inconclusive` | `runner_error` |
| Approval declined or unavailable | `not_run` | No run row |

Do not infer success from output text. `passed` requires a launched profile check with process exit code 0. Keep diagnosis state unchanged.

## Migration and Report-Version Proposal

Add migration `002_verification_runner_fields`; migration 001 is immutable. Migration 002 creates `verification_runs_v2` with columns `investigation_id`, `verification_run_id`, `check_id`, `argv_json`, `isolation_mode`, `approval_source`, `status`, `started_at`, `finished_at`, `duration_ms`, `exit_code`, `stdout_excerpt`, `stderr_excerpt`, `stdout_truncated`, `stderr_truncated`, and nullable `reason_code`. It also creates `report_versions`, which records report schema v3 or v4. Add `CHECK` constraints for check IDs, modes, sources, statuses, nonnegative duration, boolean truncation fields, and the reason-code list above, plus a cascading investigation FK and `investigation_id` index. The legacy Phase 5 `verification_runs` table remains intact so migration does not discard its valid v1-shaped rows or invent execution provenance. The status trigger accepts a matching actual run in either table.

**Ruling:** Keep the Phase 5 `verification_runs` table and add `verification_runs_v2`, rather than replacing the legacy table. Existing Phase 5 tests and saved reports can contain v1-shaped run entries that have no check ID, isolation mode, or approval source. Retaining them avoids fabricated provenance and data loss; the cost is an additional table and version-aware retrieval.

The report contract is currently schema v3 and says later field changes require an explicit versioned decision. Recommendation: bump report schema to v4 when adding the expanded verification run object, preserving all existing v3 fields and the nested Phase 2 v1 input. This version choice is part of the plan approval gate.

## Exact Files and TDD Tasks

**Create:**

- `investigator/verification/__init__.py`
- `investigator/verification/models.py`
- `investigator/verification/profiles.py`
- `investigator/verification/paths.py`
- `investigator/verification/approval.py`
- `investigator/verification/runtime.py`
- `investigator/verification/runner.py`
- `tests/unit/test_verification_profiles.py`
- `tests/unit/test_verification_paths.py`
- `tests/unit/test_verification_approval.py`
- `tests/unit/test_verification_runtime.py`
- `tests/unit/test_verification_runner.py`
- `tests/integration/test_verification_persistence.py`
- `tests/integration/test_verification_containers.py`
- `tests/fixtures/repositories/builders.py` (dynamic `tmp_path` builders only; no checked-in repositories or nested `.git`).

**Modify after Phase 5 is complete:** `investigator/cli.py`, `investigator/redaction.py` (fail-safe redaction of a truncated unterminated private-key block), Phase 5 persistence schema/store and report models/serializer, `.gitignore` only if fixture artifacts require it, `README.md`, `PROJECT_SPEC.md`, and `PROGRESS.md`.

### Task 1: Profiles, path safety, and approval gate

- [x] First write `test_only_pytest_and_ruff_profiles_are_constructible`, `test_arbitrary_command_is_not_a_profile`, `test_rejects_shell_metacharacters`, `test_rejects_parent_traversal`, `test_rejects_symlink_escape`, `test_log_injected_command_does_not_change_argv`, `test_model_text_cannot_supply_profile_or_approval`, `test_decline_leaves_not_run`, and `test_noninteractive_without_approve_flag_leaves_not_run`.
- [x] Run the focused tests and confirm expected missing API/assertion failures.
- [x] Implement profile registry, target validation, `VerificationPlanV1`, and approval handling.
- [x] Rerun focused tests.

### Task 2: Runtime, bounded output, and outcome mapping

- [x] First write `test_docker_and_podman_argv_have_all_safety_flags`, `test_runtime_unavailable_fails_closed`, `test_image_missing_does_not_pull`, `test_missing_profile_dependency_is_inconclusive`, `test_timeout_kills_and_removes_container`, `test_nonzero_check_is_failed`, `test_zero_exit_is_passed`, `test_runner_error_is_inconclusive`, `test_stdout_stderr_are_bounded_and_redacted`, and `test_truncated_private_key_output_is_redacted`.
- [x] Use injected mocked `Popen`/reader/runtime interfaces; no real containers in unit tests.
- [x] Run focused tests to observe expected failures, then implement fixed argv generation, runtime detection, preflight, bounded concurrent pipe drains, redaction, timeout cleanup, and result mapping.
- [x] Rerun focused tests. If a required runtime flag is rejected, return `sandbox_error`; do not retry with weaker flags.

### Task 3: Persistence and CLI approval surface

- [x] First write `test_verify_prints_plan_before_prompt`, `test_verify_decline_does_not_run_or_persist`, `test_verify_noninteractive_requires_flag`, `test_host_execution_requires_second_opt_in`, `test_verify_persists_run_and_updates_status`, `test_persisted_output_has_no_synthetic_secret`, and `test_cli_never_runs_verify_during_investigate`.
- [x] Run focused tests and confirm failures for the missing CLI/store surface.
- [x] Implement migration 002 only after approved Phase 5 DDL is present; add a versioned report serializer per the approved schema-version decision.
- [x] Implement `verify <investigation_id> --check-id {pytest,ruff} [--target RELATIVE] [--repo-path PATH] [--image IMAGE] [--timeout 1..300] [--allow-host-execution] [--approve-execution]`. JSON goes to stdout; readable plan/summary goes to stderr.
- [x] Rerun focused persistence and CLI tests.

### Task 4: Controlled scenarios and integration tests

- [x] First write dynamic builders for a pytest fixture that fails and one that passes. Assert `failed` for the still-failing scenario and `passed` for the passing scenario using a mocked executor.
- [x] Write a dynamic timeout/missing-runtime case and assert `inconclusive` with the exact reason code.
- [x] Add container integration tests that skip with an explicit reason unless Docker/Podman is reachable and the selected local image is present. Never pull an image for the test.
- [x] Run all unit tests; report the integration test count and whether container tests ran or were skipped.

### Task 5: Review and verify

- [ ] Request a Daybreak command-runner/path/approval audit after implementation if its local scan is available; do not send source or secrets to a hosted scan without confirming its local/privacy behavior. DevOpsmith guidance is limited to container isolation; no deployment configuration is in scope.
- [x] Run `ruff check .`, `pytest`, and Semgrep only if installed locally. Distinguish repository test execution from target-project verification.
- [x] Record exact commands, exit codes, pass/fail counts, container integration skip/run result, and host runtime observation in `PROGRESS.md`.
- [x] Stop before Phase 7; do not commit or push without a separate request.

## Plan Gate

The user approved this plan and its schema v4 decision. The migration
table-retention ruling above addresses the implemented Phase 5 schema and
preserves existing v1-shaped data. Implement Phase 6 after the verified
Phase 5 baseline. Stop before Phase 7; do not commit or push without a
separate request.

# Phase 4 Git Context and Correlation Implementation Plan

> **For agentic workers:** Use `superpowers:executing-plans` and native red-green-refactor TDD. User approved implementation and resolved bounds on 2026-12-30.

**Goal:** Collect bounded, read-only local Git context and attach deterministic, explicitly hypothetical correlations to Phase 3 evidence.

**Architecture:** Keep Git collection separate from diagnosis and correlation. Use fixed Git subprocess argument vectors, parse only metadata/name-status output, and preserve Phase 3 results on all repository-context failures. The CLI owns the report envelope and passes sanitized Phase 3 evidence into a pure correlation engine.

**Tech Stack:** Python 3.13.12 stdlib (`subprocess`, `pathlib`, frozen slotted `dataclasses`, `enum`), local Git CLI 2.53.0.windows.2, pytest 9.1.1, Ruff 0.17.8.

**Spec:** `PROJECT_SPEC.md`, FR-04/FR-05, Phase 4 Approved Decisions, Phase 4 roadmap.

## Global Constraints

- Keep runtime dependencies at stdlib only; no GitPython or GitHub API.
- Use only fixed read-only, non-interactive Git commands; never execute repo content, hooks, or commands from logs or metadata.
- Preserve Phase 2 `input` unchanged; nested `input.schema_version` remains 1.
- Every correlation is `relationship="hypothesis"`; never claim verified causation.
- Redact commit subjects before including them in the report; do not include full diffs.
- Build integration repositories dynamically under `tmp_path`; never commit nested `.git` directories.

## Review Focus

- An option-looking `--commit` value must be rejected before it can be interpreted as a Git option; validate SHA syntax and use `rev-parse --verify --end-of-options`.
- A malicious repo config must not invoke a pager, hook, fsmonitor, external diff, or textconv; pass disabling command config on every invocation and assert subprocess arguments.
- NUL/newline/unicode filenames and rename pairs must remain correctly parsed from `--name-status -z` output; cover them in repository tests.
- A detached HEAD, empty repository, shallow history, or invalid anchor must return structured partial context and preserve Phase 3 diagnosis.
- Commit subject secrets must be redacted before JSON or terminal output; use only synthetic values and assert the raw value is absent.

## Proposed Data Contracts

All records are frozen, slotted dataclasses. Enum values serialize as lowercase strings.

```python
class RepositoryContextStatus(StrEnum):
    AVAILABLE = "available"
    NOT_PROVIDED = "not_provided"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"

class RepositoryReasonCode(StrEnum):
    PATH_NOT_FOUND = "path_not_found"
    NOT_GIT_WORKTREE = "not_git_worktree"
    GIT_UNAVAILABLE = "git_unavailable"
    REPOSITORY_UNREADABLE = "repository_unreadable"
    GIT_TIMEOUT = "git_timeout"
    GIT_COMMAND_FAILED = "git_command_failed"
    EMPTY_REPOSITORY = "empty_repository"
    INVALID_COMMIT_SHA = "invalid_commit_sha"
    COMMIT_NOT_FOUND = "commit_not_found"

class ChangedFileStatus(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"

@dataclass(frozen=True, slots=True)
class ChangedFileV1:
    status: ChangedFileStatus
    path: str
    previous_path: str | None = None  # populated for a rename

@dataclass(frozen=True, slots=True)
class CommitSummaryV1:
    commit_sha: str                 # full canonical object ID
    short_sha: str
    author_date: str                # Git ISO-8601 author date
    subject: str                    # Phase 2 redacted text
    changed_files: tuple[ChangedFileV1, ...]

@dataclass(frozen=True, slots=True)
class RepositoryContextV1:
    status: RepositoryContextStatus
    repo_path: str | None
    branch: str | None
    detached: bool | None
    shallow: bool | None
    truncated_history: bool
    anchor_commit_sha: str | None
    lookback_limit: int
    commits: tuple[CommitSummaryV1, ...]
    workflow_files: tuple[str, ...]  # direct file paths present under .github/workflows
    reason_code: RepositoryReasonCode | None
    warning_codes: tuple[RepositoryReasonCode, ...]

@dataclass(frozen=True, slots=True)
class CorrelationResultV1:
    correlation_id: str              # stable within a report, e.g. C0001
    rule_id: str
    relationship: Literal["hypothesis"]
    basis: str
    evidence_ids: tuple[str, ...]
    commit_sha: str | None
    file_path: str | None
    strength: EvidenceStrength
    hypothesis: str
```

`collect_repository_context(repo_path, commit_sha, lookback=10) -> RepositoryContextV1` anchors at the resolved supplied SHA or HEAD. `correlate(findings, evidence, repository_context) -> tuple[CorrelationResultV1, ...]` is pure and returns no correlations for unavailable/not-provided context except the explicit weak `recent_commit_context` record when repository inspection succeeded and no direct match exists. A positive `--git-lookback` is required, with an approved 100-commit maximum. Each Git command uses the approved fixed 5-second timeout.

## Correlation Rules

| `rule_id` | Trigger | Match criteria | Strength | Hypothesis wording |
|---|---|---|---|---|
| `dep_manifest_change` | Phase 3 category is `missing_dependency` or `dependency_install_failure` | Changed path matches requirements files, `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile*`, `poetry.lock`, or `uv.lock` | High for direct changed-manifest match | “A dependency/build manifest changed in inspected history and may relate to this dependency finding.” |
| `failing_file_change` | Finding contains a traceback path, test ID path, or error location | Normalized repo-relative finding path equals a changed path or a rename endpoint | High for exact path match | “The cited failing file changed in inspected history and may relate to this finding.” |
| `workflow_config_change` | Known step context or `command_exit_failure` | A workflow file under `.github/workflows/` changed in the lookback | Low | “A workflow configuration changed recently; this is temporal context only.” |
| `recent_commit_context` | Repository inspected with no direct overlap | No manifest, failing-file, or workflow match for the finding | Low | “Repository history was inspected; no direct changed-file match was found.” |

All records use `relationship="hypothesis"`, link only evidence IDs that support the trigger, and include the matching full commit SHA/path where a match exists. The latest matching commit is emitted per rule/evidence pair; exact deduplication behavior is fixed by the correlation tests.

## Security and Git Invocation

- Run `subprocess.run(argv, cwd=validated_repo, shell=False, capture_output=True, timeout=5, check=False, env=...)`; set `GIT_TERMINAL_PROMPT=0`, `GIT_PAGER=cat`, `PAGER=cat`, and `GIT_OPTIONAL_LOCKS=0`.
- Prefix invocations with `--no-pager` and command-line `-c core.pager=cat -c core.fsmonitor=false -c diff.external= -c core.hooksPath=<empty temp directory>`; include `--no-ext-diff --no-textconv` for name-status collection.
- For a supplied commit, accept only 7–40 hexadecimal characters and resolve via `git rev-parse --verify --end-of-options <sha>^{commit}`. Use only the returned canonical SHA in later Git calls. For path-limited commands, put `--` before path arguments. Enumerate direct file paths under `.github/workflows/` with `pathlib` (names only, no file reads) so tracked and untracked workflow files can be reported.
- Use report schema v5 because the existing project already emits v4. Preserve all v4 sections and the nested Phase 2 v1 input. Migration 003 extends stored repository context fields, while Phase 4 correlation/context data is stored through the existing normalized tables.
- Do not include Git stderr verbatim in reports. Map missing executable, timeout, nonzero command, bad worktree, empty history, and unresolved SHA to the reason codes above.
- Parse NUL-delimited Git output as bytes/UTF-8 with replacement; redact commit subject using `redact_secrets` before constructing a report. Git output and all source fields remain untrusted.

## Exact Files

**Create:**
- `investigator/repository_model.py` — repository and correlation dataclasses/enums above.
- `investigator/repository.py` — repo validation, safe subprocess wrapper, commit metadata collection, filesystem-only workflow filename listing, NUL name-status parsing.
- `investigator/correlation.py` — pure deterministic correlation rules.
- `tests/helpers/git_repo_factory.py` — tmp-path repository builder using explicit Git calls for tests only.
- `tests/unit/test_repository.py` — fake-runner and input/argument safety tests.
- `tests/unit/test_correlation.py` — rule matching, evidence links, strengths, hypothesis-only wording, and no-match behavior.
- `tests/integration/test_repository_integration.py` — temporary repository, detached, empty, shallow, and secret-redaction scenarios.
- `tests/unit/test_cli_repository.py` — report schema, fallback and CLI lookback tests.

**Modify:**
- `investigator/cli.py` — add `--git-lookback`, collect context, correlate, emit report schema v5, and extend terminal summary.
- `investigator/report_model.py`, `investigator/report_serializer.py` — preserve the full v4 report and serialize v5 Git context.
- `investigator/persistence/schema.py`, `investigator/persistence/store.py` — migration 003 and v5 context/correlation persistence.
- `README.md` — document local repository analysis, lookback, report version, and graceful fallback.
- `PROJECT_SPEC.md` — mark Phase 4 implementation/test tasks complete after verification.
- `PROGRESS.md` — record files, verified checks, and the next open gate.

## TDD Tasks

### Task 1: Repository Result Contracts

**Files:** Create `tests/unit/test_repository.py`; create `investigator/repository_model.py`.

- [x] Write tests for enum JSON values, rename path shape, and `not_provided`, `partial`, and `unavailable` records.
- [x] Confirm initial missing-module failure, then add frozen/slotted enums and dataclasses from Proposed Data Contracts.
- [x] Rerun contract tests and confirm pass.

### Task 2: Safe Git Context Collection

**Files:** Create `tests/helpers/git_repo_factory.py`, `tests/integration/test_repository_integration.py`; implement `investigator/repository.py`; extend `tests/unit/test_repository.py`.

- [x] Add unit tests for non-Git paths, invalid and flag-like SHA, missing executable, timeout, `shell=False`, the fixed timeout, and disabling Git arguments.
- [x] Add temporary Git integration tests for commit metadata, bounded history, name-status records, tracked/untracked workflow names, detached HEAD, empty/shallow history, unresolved SHA, parent-worktree rejection, and synthetic subject redaction.
- [x] Confirm red-phase failures for missing modules and parent-worktree validation, then implement the safe collector and structured fallbacks.
- [x] Rerun repository tests and confirm pass without mutating the inspected repository.

### Task 3: Deterministic Hypothesis Correlations

**Files:** Create `tests/unit/test_correlation.py`; create `investigator/correlation.py`.

- [x] Write tests for all four rules, exact and renamed path matches, evidence links, strength, hypothesis-only relationship, and no direct match.
- [x] Confirm the intended missing-module failure, then implement deterministic `correlate(findings, evidence, repository_context)`.
- [x] Rerun the correlation tests and confirm pass.

### Task 4: CLI Report Integration

**Files:** Create `tests/unit/test_cli_repository.py`; modify `investigator/cli.py` and `README.md`.

- [x] Write tests for `--git-lookback`, report schema v5, unchanged nested v1 input, context/correlations, no-repo fallback, persistence round-trip, and preserved Phase 3 diagnoses.
- [x] Confirm red failures for the missing v5 envelope and persistence adapter.
- [x] Add collector/correlator integration, migration 003, and readable repository/correlation summary; document usage and fallbacks.
- [x] Rerun CLI, persistence, and migration tests and confirm pass.

### Task 5: Full Verification and Handoff

**Files:** Modify `PROJECT_SPEC.md` and `PROGRESS.md`.

- [x] Run `ruff check .` and `pytest`; Semgrep is unavailable locally and was not run.
- [x] Record exact command output summaries and exit codes; mark Phase 4 roadmap items complete.
- [x] Update PROGRESS and stop before the next undecided phase; no Phase 7 code is started.

Approved on 2026-12-30: default lookback 10, maximum 100, fixed 5-second timeout, and report schema v5. Implement one red-green-refactor task at a time. Never mutate the inspected repository or execute commands found in logs, commits, or repository files.

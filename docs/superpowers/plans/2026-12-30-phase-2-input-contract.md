# Phase 2 Input Contract Implementation Plan

> **For agentic workers:** Execute natively in this session with red-green-refactor TDD. The user approved this plan and its four adjustments.

**Goal:** Implement the approved v1 input contract for a local-first CLI that accepts bounded, redacted pipeline logs and optional context.

**Architecture:** Use stdlib dataclasses and argparse. Keep input modeling, validation, bounded ingestion, and redaction in focused `investigator` modules. Do not inspect Git history or implement Phase 3 diagnosis/step parsing.

**Tech Stack:** Python 3.13.12, stdlib, pytest 9.1.1, Ruff 0.17.8.

**Spec:** `PROJECT_SPEC.md`, Phase 2 Input Contract (v1).

## Global Constraints

- Keep deterministic behavior local and zero-cost.
- Read no more than `max_log_bytes + 1` bytes from file or stdin.
- Redact before display; never retain matched secret values in spans.
- Preserve all newline sequences during multiline private-key redaction.
- Local repository paths are captured only; no Git commands or writes.
- Use tests under `tests/unit/`; do not create frontend or API scaffolding.

## Review Focus

- Input exactly at the byte limit succeeds; one byte over fails without an unbounded read.
- File and stdin paths obey the same bound and produce the same contract.
- Multiline key redaction retains line numbering and spans index redacted text.
- Missing optional repository and metadata remain valid partial input.
- Redaction handles overlapping credential patterns without exposing raw values.

## Tasks

### Task 1: Input model and validation

**Files:** Create `investigator/__init__.py`, `investigator/input_model.py`, `investigator/validation.py`, `tests/unit/test_input_model.py`, `tests/unit/test_validation.py`.

1. Add failing tests for v1 serialization, optional null context, and structured error fields/codes.
2. Run the focused tests and confirm expected missing-model failures.
3. Implement frozen, slotted dataclasses for input and validation errors.
4. Run focused tests, then refactor while green.

### Task 2: Deterministic secret redaction

**Files:** Create `investigator/redaction.py`, `tests/unit/test_redaction.py`.

1. Add synthetic fixtures and failing tests for GitHub PATs, AWS access/secret key forms, Authorization/Bearer values, generic password/secret/token assignments, and private-key blocks.
2. Assert raw values are absent, exact newline sequences are preserved, and spans index `[REDACTED:<type>]` in redacted text with accurate one-based line numbers.
3. Implement ordered, non-overlapping regex redaction with redacted-text offsets.
4. Run focused tests, then refactor while green.

### Task 3: Bounded log ingestion and format detection

**Files:** Create `investigator/ingestion.py`, `tests/unit/test_ingestion.py`.

1. Add failing tests for file/stdin reads, empty/unreadable/invalid UTF-8 logs, exact-limit and over-limit inputs, and missing context.
2. Assert the reader requests no more than `max_log_bytes + 1` bytes.
3. Implement bounded binary reads and format detection for `##[group]`, `##[endgroup]`, `##[error]`, `##[warning]`, `::group::`, `::endgroup::`, `::error`, and `::warning`; classify other input as plain text.
4. Run focused tests, then refactor while green.

### Task 4: CLI and end-to-end input contract

**Files:** Create `investigator/cli.py`, `investigator/__main__.py`, `tests/unit/test_cli.py`; modify `README.md`.

1. Add failing CLI tests for file and stdin inputs, JSON stdout, readable summary stderr, exit status 0 for full and partial valid input, and non-zero status 2 with structured errors for invalid input.
2. Implement `--log-file`, `--repo-path`, `--job`, `--step`, `--commit`, and `--max-log-bytes`.
3. Run focused tests, then refactor while green; document the invocation.

### Task 5: Full verification and handoff

1. Run `ruff check .` and `pytest`; record exact output and exit codes.
2. Update `PROJECT_SPEC.md` Phase 2 checkboxes and `PROGRESS.md` with verified results and a handoff entry.
3. Stop before Phase 3 and present its three open decisions.

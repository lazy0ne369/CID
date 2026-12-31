# Phase 5 Persistence and Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Persist versioned, secret-redacted investigation reports locally in SQLite and expose backward-compatible CLI retrieval commands.

**Architecture:** Keep the existing deterministic Phase 2/3 pipeline and input contract. Add frozen stdlib dataclasses for the v3 report, a transactional SQLite store with one forward-only migration, and a CLI adapter that reconstructs reports from normalized rows. Phase 4 repository context is optional; this phase does not implement Git collection or verification execution.

**Tech Stack:** Python 3.13.12, stdlib `dataclasses`, `sqlite3`, `json`, `argparse`, `uuid`, and `datetime`; pytest 9.1.1; Ruff 0.17.8.

**Spec:** `PROJECT_SPEC.md`, Phase 5 Approved Decisions, FR-05, FR-07, FR-09, and section 5.

## Global Constraints

- Keep runtime dependencies at zero beyond the Python standard library.
- Use local SQLite at `.investigator/investigations.db`; no required environment variables or hosted services.
- Preserve the Phase 2 v1 input object structure inside the report's `input` key.
- Store no unredacted logs or secret values; redact untrusted free-text before persistence and report export.
- Keep facts, hypotheses, recommendations, and verification state separate.
- In Phase 5, verification state is always `not_run`; do not execute verification commands.
- Treat repository and log content as untrusted; never execute text found in them.
- Use strict red-green-refactor TDD and report only checks actually run.

## Review Focus

- Empty, unknown, and partial reports still persist and round-trip with distinct `diagnosis_status` and `verification_status` values.
- A failed migration rolls back all DDL and the migration marker.
- Secrets in source paths, manual metadata, log text, evidence, commit subjects, and changed paths do not appear in rows or database bytes.
- A newer or unrelated/corrupt SQLite file is rejected without destructive recovery.
- Legacy invocation with Phase 2/3 flags still runs the implicit `investigate` command.

## Exact Proposed Report Contract

`InvestigationReportV3` serializes these top-level keys in this order:

```json
{
  "schema_version": 3,
  "investigation": {"id": "<uuid>", "created_at": "<UTC ISO-8601>", "updated_at": "<UTC ISO-8601>"},
  "input": {"schema_version": 1, "log": {}, "repository_path": null, "metadata": {}},
  "normalized_log": {},
  "steps": [],
  "findings": [],
  "evidence": [],
  "repository_context": null,
  "correlations": [],
  "diagnoses": [],
  "unknown_outcome": null,
  "recommendations": [],
  "lifecycle": {"investigation_status": "completed", "diagnosis_status": "unknown", "verification_status": "not_run"},
  "verification_runs": []
}
```

The Phase 2 input keeps the same fields and object nesting; the new exporter applies the existing deterministic redactor to any free-text strings that cross the persistence/export boundary. Reuse `InvestigationInputV1`, `LogInputV1`, `NormalizedLogV1`, `StepSpanV1`, `ExtractedFindingV1`, and `EvidenceItemV1` where their shapes fit. Add these frozen/slotted models in `investigator/report_model.py`:

- `InvestigationV1(investigation_id: str, created_at: str, updated_at: str)`.
- `RepositoryContextV1(status: Literal['not_provided','available','partial','unavailable'], repository_path: str | None, branch: str | None, anchor_commit: str | None, is_shallow: bool | None, workflow_paths: tuple[str,...], commits: tuple[CommitSummaryV1,...], warning: str | None)`.
- `CommitSummaryV1(commit_sha: str, short_sha: str, author_date: str, subject: str, changed_files: tuple[ChangedFileV1,...])`; `ChangedFileV1(status: str, path: str, previous_path: str | None)`.
- `CorrelationResultV1(correlation_id: str, rule_id: str, basis: str, strength: EvidenceStrength, hypothesis: str, evidence_ids: tuple[str,...], commit_sha: str | None, path: str | None)`.
- `DiagnosisV2(diagnosis_id: str, rule_id: str, category: FailureCategory, specificity_tier: SpecificityTier, evidence_strength: EvidenceStrength, rationale: str, evidence_ids: tuple[str,...], rank: int)`; it omits `recommended_next_action`.
- `UnknownOutcomeV2(rule_id: str, category: Literal['unknown'], rationale: str, evidence_ids: tuple[str,...], evidence_strength: EvidenceStrength)`; it also omits the Phase 3 embedded action. Persist unknown outcomes as a `diagnoses` row with category `unknown`; reconstruct it into the report's separate `unknown_outcome` key.
- `RecommendationV1(recommendation_id: str, diagnosis_id: str | None, ordinal: int, action: str)`; actions live only here.
- `VerificationRunV1(verification_run_id: str, status: Literal['passed','failed','inconclusive'], check_name: str, command: tuple[str,...], started_at: str, finished_at: str | None, exit_code: int | None, redacted_output: str)`.
- `LifecycleStatusV1(investigation_status: Literal['created','processing','completed','failed'], diagnosis_status: Literal['diagnosed','insufficient_evidence','unknown'], verification_status: Literal['not_run','passed','failed','inconclusive'])`.
- `InvestigationReportV3(investigation: InvestigationV1, input: InvestigationInputV1, normalized_log: NormalizedLogV1, steps: tuple[StepSpanV1,...], findings: tuple[ExtractedFindingV1,...], evidence: tuple[EvidenceItemV1,...], repository_context: RepositoryContextV1 | None, correlations: tuple[CorrelationResultV1,...], diagnoses: tuple[DiagnosisV2,...], unknown_outcome: UnknownOutcomeV2 | None, recommendations: tuple[RecommendationV1,...], lifecycle: LifecycleStatusV1, verification_runs: tuple[VerificationRunV1,...])`.

`UnknownOutcomeV1` remains the Phase 3 source type; the v3 serializer maps it into `UnknownOutcomeV2` and moves its action to a `RecommendationV1`. All user/repository-controlled text is redacted before persistence or export, including nested input free-text, log-derived messages/excerpts, repository paths, commit subjects, and changed paths. No JSON snapshot is stored: retrieval reconstructs the report from normalized rows.

## Exact Migration 001 DDL

Each connection runs `PRAGMA foreign_keys = ON`. Apply the migration inside `BEGIN IMMEDIATE` / `COMMIT`; execute statements individually rather than using a helper that implicitly commits. On error, `ROLLBACK`. After all DDL and the status trigger are created, insert `(1, '001_initial_schema', <current UTC ISO-8601>)` into `schema_migrations` in the same transaction. Migration tracking uses integer version `1` and name `001_initial_schema`. If the greatest recorded version exceeds the app's latest version, raise `UnsupportedSchemaVersion` without modifying the database. If a nonempty SQLite database lacks `schema_migrations`, report a clear invalid-database error instead of adopting or overwriting it.

```sql
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    applied_at TEXT NOT NULL
);
CREATE TABLE investigations (
    investigation_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    input_repository_path TEXT,
    input_job TEXT,
    input_step TEXT,
    input_commit_ref TEXT,
    investigation_status TEXT NOT NULL CHECK (investigation_status IN ('created','processing','completed','failed')),
    diagnosis_status TEXT NOT NULL CHECK (diagnosis_status IN ('diagnosed','insufficient_evidence','unknown')),
    verification_status TEXT NOT NULL DEFAULT 'not_run' CHECK (verification_status IN ('not_run','passed','failed','inconclusive')),
    report_schema_version INTEGER NOT NULL CHECK (report_schema_version = 3)
);
CREATE TABLE log_inputs (
    investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('file','stdin')),
    source_path TEXT,
    log_format TEXT NOT NULL CHECK (log_format IN ('github_actions','plain_text')),
    redacted_text TEXT NOT NULL,
    redactions_json TEXT NOT NULL,
    display_text TEXT NOT NULL,
    matching_text TEXT NOT NULL,
    line_count INTEGER NOT NULL CHECK (line_count >= 0)
);
CREATE TABLE steps (
    step_id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    step_path_json TEXT NOT NULL,
    start_line INTEGER NOT NULL CHECK (start_line > 0),
    end_line INTEGER NOT NULL CHECK (end_line >= start_line),
    closed INTEGER NOT NULL CHECK (closed IN (0,1)),
    UNIQUE (investigation_id, ordinal), UNIQUE (investigation_id, step_id)
);
CREATE TABLE findings (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    finding_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    line_number INTEGER NOT NULL CHECK (line_number > 0),
    step_path_json TEXT,
    test_id TEXT,
    exit_code INTEGER,
    PRIMARY KEY (investigation_id, finding_id)
);
CREATE TABLE evidence_items (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    evidence_id TEXT NOT NULL,
    line_start INTEGER NOT NULL CHECK (line_start > 0),
    line_end INTEGER NOT NULL CHECK (line_end >= line_start),
    step_path_json TEXT,
    excerpt TEXT NOT NULL,
    PRIMARY KEY (investigation_id, evidence_id)
);
CREATE TABLE evidence_findings (
    investigation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    PRIMARY KEY (investigation_id, evidence_id, finding_id),
    FOREIGN KEY (investigation_id, evidence_id) REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE,
    FOREIGN KEY (investigation_id, finding_id) REFERENCES findings(investigation_id, finding_id) ON DELETE CASCADE
);
CREATE TABLE repository_contexts (
    investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('not_provided','available','partial','unavailable')),
    repository_path TEXT,
    branch TEXT,
    anchor_commit TEXT,
    is_shallow INTEGER CHECK (is_shallow IN (0,1)),
    workflow_paths_json TEXT NOT NULL DEFAULT '[]',
    warning TEXT
);
CREATE TABLE repository_commits (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    commit_sha TEXT NOT NULL,
    short_sha TEXT NOT NULL,
    author_date TEXT NOT NULL,
    redacted_subject TEXT NOT NULL,
    PRIMARY KEY (investigation_id, commit_sha)
);
CREATE TABLE changed_files (
    investigation_id TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    change_status TEXT NOT NULL,
    path TEXT NOT NULL,
    previous_path TEXT,
    PRIMARY KEY (investigation_id, commit_sha, ordinal),
    FOREIGN KEY (investigation_id, commit_sha) REFERENCES repository_commits(investigation_id, commit_sha) ON DELETE CASCADE
);
CREATE TABLE correlations (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    correlation_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    basis TEXT NOT NULL,
    strength TEXT NOT NULL CHECK (strength IN ('high','medium','low')),
    hypothesis TEXT NOT NULL,
    commit_sha TEXT,
    path TEXT,
    PRIMARY KEY (investigation_id, correlation_id),
    FOREIGN KEY (investigation_id, commit_sha) REFERENCES repository_commits(investigation_id, commit_sha) ON DELETE CASCADE
);
CREATE TABLE correlation_evidence (
    investigation_id TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (investigation_id, correlation_id, evidence_id),
    FOREIGN KEY (investigation_id, correlation_id) REFERENCES correlations(investigation_id, correlation_id) ON DELETE CASCADE,
    FOREIGN KEY (investigation_id, evidence_id) REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE
);
CREATE TABLE diagnoses (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    diagnosis_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    category TEXT NOT NULL,
    specificity_tier TEXT NOT NULL,
    evidence_strength TEXT NOT NULL CHECK (evidence_strength IN ('high','medium','low')),
    rationale TEXT NOT NULL,
    rank INTEGER NOT NULL CHECK (rank > 0),
    PRIMARY KEY (investigation_id, diagnosis_id), UNIQUE (investigation_id, rank)
);
CREATE TABLE diagnosis_evidence (
    investigation_id TEXT NOT NULL,
    diagnosis_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (investigation_id, diagnosis_id, evidence_id),
    FOREIGN KEY (investigation_id, diagnosis_id) REFERENCES diagnoses(investigation_id, diagnosis_id) ON DELETE CASCADE,
    FOREIGN KEY (investigation_id, evidence_id) REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE
);
CREATE TABLE recommendations (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    recommendation_id TEXT NOT NULL,
    diagnosis_id TEXT,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    action TEXT NOT NULL,
    PRIMARY KEY (investigation_id, recommendation_id), UNIQUE (investigation_id, ordinal),
    FOREIGN KEY (investigation_id, diagnosis_id) REFERENCES diagnoses(investigation_id, diagnosis_id) ON DELETE CASCADE
);
CREATE TABLE verification_runs (
    investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
    verification_run_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('passed','failed','inconclusive')),
    check_name TEXT NOT NULL,
    command_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    exit_code INTEGER,
    redacted_output TEXT NOT NULL,
    PRIMARY KEY (investigation_id, verification_run_id)
);
CREATE TRIGGER enforce_investigation_status_transition
BEFORE UPDATE OF investigation_status ON investigations
WHEN NOT (
    OLD.investigation_status = NEW.investigation_status OR
    (OLD.investigation_status = 'created' AND NEW.investigation_status = 'processing') OR
    (OLD.investigation_status = 'processing' AND NEW.investigation_status IN ('completed','failed'))
)
BEGIN
    SELECT RAISE(ABORT, 'invalid investigation status transition');
END;
CREATE TRIGGER investigations_must_start_created
BEFORE INSERT ON investigations
WHEN NEW.investigation_status <> 'created'
BEGIN
    SELECT RAISE(ABORT, 'investigation must start in created status');
END;
CREATE TRIGGER require_verification_run_for_final_status
BEFORE UPDATE OF verification_status ON investigations
WHEN NEW.verification_status <> 'not_run'
 AND NOT EXISTS (
    SELECT 1 FROM verification_runs
    WHERE investigation_id = NEW.investigation_id
      AND status = NEW.verification_status
 )
BEGIN
    SELECT RAISE(ABORT, 'verification status requires a matching recorded run');
END;
CREATE INDEX idx_investigations_created_at ON investigations(created_at);
CREATE INDEX idx_log_inputs_investigation_id ON log_inputs(investigation_id);
CREATE INDEX idx_steps_investigation_id ON steps(investigation_id);
CREATE INDEX idx_findings_investigation_id ON findings(investigation_id);
CREATE INDEX idx_evidence_items_investigation_id ON evidence_items(investigation_id);
CREATE INDEX idx_evidence_findings_investigation_id ON evidence_findings(investigation_id);
CREATE INDEX idx_repository_contexts_investigation_id ON repository_contexts(investigation_id);
CREATE INDEX idx_repository_commits_investigation_id ON repository_commits(investigation_id);
CREATE INDEX idx_changed_files_investigation_id ON changed_files(investigation_id);
CREATE INDEX idx_correlations_investigation_id ON correlations(investigation_id);
CREATE INDEX idx_correlation_evidence_investigation_id ON correlation_evidence(investigation_id);
CREATE INDEX idx_diagnoses_investigation_id ON diagnoses(investigation_id);
CREATE INDEX idx_diagnosis_evidence_investigation_id ON diagnosis_evidence(investigation_id);
CREATE INDEX idx_recommendations_investigation_id ON recommendations(investigation_id);
CREATE INDEX idx_verification_runs_investigation_id ON verification_runs(investigation_id);
```

## Status and CLI Decisions to Implement

- Lifecycle transitions: `created -> processing -> completed|failed`; `completed` and `failed` are terminal. Implement `transition_status(current, target)` as a pure function and enforce the same rule in store updates.
- `diagnosis_status`: `diagnosed` when at least one non-unknown deterministic diagnosis exists; `insufficient_evidence` when Phase 3 supplies its unknown outcome (persisted as a `diagnoses` row with category `unknown`); otherwise `unknown` while diagnosis has not been produced or investigation failed before diagnosis.
- `verification_status`: `not_run` for every Phase 5 report. No Phase 5 operation inserts a verification run. The table permits only actual Phase 6 run results, and non-`not_run` investigation state requires at least one persisted run.
- Existing invocations with no subcommand are rewritten as `investigate` if the first token is not one of `investigate`, `list`, `show`, or `delete`. Existing flags (`--log-file`, `--repo-path`, `--job`, `--step`, `--commit`, `--max-log-bytes`, `--context-lines`) retain their meanings. `--db-path` and `--no-persist` belong to `investigate`; `--db-path` also selects storage for retrieval commands.
- `investigate`: successful JSON on stdout, readable summary on stderr, exit 0; existing input validation envelope and exit 2; safe persistence errors exit 3.
- `list`: JSON array on stdout with `investigation_id`, `created_at`, all three statuses, primary diagnosis category (nullable), and log format; count/status summary on stderr; exit 0 even for empty results.
- `show ID`: report JSON on stdout and summary on stderr; missing ID exits 3 with a structured JSON error.
- `delete ID`: JSON confirmation on stdout and summary on stderr; missing ID exits 3. Delete only the requested ID; foreign-key cascades remove all children.
- `--no-persist` bypasses store initialization entirely and must not create the default DB directory or file.

## Exact Files and TDD Tasks

### Task 1: Report and lifecycle models

**Create:** `investigator/report_model.py`, `investigator/lifecycle.py`, `tests/unit/test_report_model.py`, `tests/unit/test_lifecycle.py`.

- [x] Write `test_report_v3_has_approved_top_level_sections`, `test_report_keeps_phase2_input_shape`, `test_report_serializes_dataclasses_to_json_values`, `test_recommendation_is_not_embedded_in_diagnosis`, `test_phase5_report_defaults_to_no_verification_runs`, `test_created_can_transition_to_processing`, `test_processing_can_transition_to_completed_or_failed`, and `test_terminal_or_skipped_transition_is_rejected`.
- [x] Run focused tests and observe expected missing-model/transition failures.
- [x] Implement frozen/slotted report dataclasses and the pure transition function.
- [x] Rerun focused tests.

### Task 2: Migration and database store

**Create:** `investigator/persistence/__init__.py`, `investigator/persistence/schema.py`, `investigator/persistence/store.py`, `tests/unit/test_persistence_migrations.py`, `tests/integration/test_persistence_roundtrip.py`, `tests/integration/test_database_errors.py`, `tests/integration/test_storage_secret_redaction.py`.

- [x] Write `test_initialize_creates_all_v1_tables`, `test_initialize_is_idempotent`, `test_connections_enable_foreign_keys`, `test_newer_schema_version_is_rejected_without_changes`, `test_unrelated_or_corrupt_database_is_rejected`, `test_failed_migration_rolls_back_ddl_and_version`, and `test_non_not_run_status_requires_matching_run`.
- [x] Write `test_round_trip_preserves_all_report_sections`, `test_round_trip_handles_unknown_partial_and_missing_repo`, `test_synthetic_verification_run_round_trips_at_store_layer_without_execution`, and `test_delete_cascades_to_every_child_table`. The synthetic store-level case runs no command and does not make a Phase 5 CLI report claim verification occurred.
- [x] Write `test_secret_values_are_absent_from_rows_and_database_bytes` with synthetic token/password/private-key values; scan every returned row and raw `.db` bytes after insert and after read.
- [x] Write `test_unwritable_database_path_returns_safe_storage_error` where reliable on the host, plus `test_corrupt_database_returns_safe_storage_error`; the latter is the required cross-platform fallback.
- [x] Run focused tests; confirm failures identify missing schema/store behavior.
- [x] Implement one transactional migration and store functions `initialize(path)`, `save_report(connection, report)`, `load_report(connection, id)`, `list_reports(connection)`, and `delete_report(connection, id)`.
- [x] Rerun focused tests; keep all databases under pytest `tmp_path`.

### Task 3: Report serialization and CLI integration

**Create:** `investigator/report_serializer.py`, `tests/unit/test_report_serializer.py`, `tests/unit/test_cli_commands.py`.

**Modify:** `investigator/cli.py`, `.gitignore`, `README.md`.

- [x] Write `test_legacy_flags_dispatch_to_investigate`, `test_explicit_investigate_persists_by_default`, `test_no_persist_creates_no_database`, `test_list_empty_and_populated_outputs_fields`, `test_show_returns_report_and_missing_id_is_nonzero`, `test_delete_cascades_and_missing_id_is_nonzero`, and `test_cli_json_stdout_and_summary_stderr`.
- [x] Write `test_serializer_emits_schema_v3`, `test_serializer_preserves_input_shape_and_redacts_free_text`, `test_serializer_handles_partial_repository_context`, and `test_serializer_keeps_verification_not_run`.
- [x] Run focused tests and confirm the expected unsupported-command/serializer failures.
- [x] Implement report construction/reconstruction and CLI routing while preserving existing Phase 2/3 validation behavior.
- [x] Add `.investigator/`, `*.db-wal`, and `*.db-shm` exclusions and local CLI examples to README.
- [x] Rerun focused tests; do not run any verification commands on behalf of an investigated project.

### Task 4: Review and verify Phase 5

**Modify:** `PROJECT_SPEC.md`, `PROGRESS.md`.

- [x] Run `ruff check .` and `pytest`; run Semgrep only if installed locally. These are repository checks, not Phase 6 target-project verification.
- [x] Report exact commands, exit codes, and observed pass/fail summaries. Record Semgrep as not installed if applicable.
- [x] Update progress with Phase 5 completion, all locked decisions, exact results, and the Phase 6 decision gate.
- [x] Stop before Phase 6. Do not commit or push without a separate request.

## Plan Gate Notes

The Phase 4 roadmap currently marks only its Git access-boundary decision complete. Its read-only context collection, metadata extraction, integration tests, and correlation are not present in the repository, so they must remain unchecked. This Phase 5 plan treats repository context as optional and persists `not_provided` when absent; it does not silently implement Phase 4. The existing Phase 3 `DiagnosisResultV1` and `UnknownOutcomeV1` embed a recommended action, while the approved Phase 5 report separates recommendations; the v3 serializer moves those actions to `recommendations` and does not emit them inside `diagnoses` or `unknown_outcome`.

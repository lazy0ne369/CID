"""Forward-only SQLite schema migrations."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]


MIGRATION_001 = Migration(
    version=1,
    name="001_initial_schema",
    statements=(
        """CREATE TABLE schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            applied_at TEXT NOT NULL
        )""",
        """CREATE TABLE investigations (
            investigation_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            input_repository_path TEXT,
            input_job TEXT,
            input_step TEXT,
            input_commit_ref TEXT,
            investigation_status TEXT NOT NULL
                CHECK (investigation_status IN ('created','processing','completed','failed')),
            diagnosis_status TEXT NOT NULL
                CHECK (diagnosis_status IN ('diagnosed','insufficient_evidence','unknown')),
            verification_status TEXT NOT NULL DEFAULT 'not_run'
                CHECK (verification_status IN ('not_run','passed','failed','inconclusive')),
            report_schema_version INTEGER NOT NULL CHECK (report_schema_version = 3)
        )""",
        """CREATE TABLE log_inputs (
            investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            source TEXT NOT NULL CHECK (source IN ('file','stdin')),
            source_path TEXT,
            log_format TEXT NOT NULL CHECK (log_format IN ('github_actions','plain_text')),
            redacted_text TEXT NOT NULL,
            redactions_json TEXT NOT NULL,
            display_text TEXT NOT NULL,
            matching_text TEXT NOT NULL,
            line_count INTEGER NOT NULL CHECK (line_count >= 0)
        )""",
        """CREATE TABLE steps (
            step_id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            step_path_json TEXT NOT NULL,
            start_line INTEGER NOT NULL CHECK (start_line > 0),
            end_line INTEGER NOT NULL CHECK (end_line >= start_line),
            closed INTEGER NOT NULL CHECK (closed IN (0,1)),
            UNIQUE (investigation_id, ordinal), UNIQUE (investigation_id, step_id)
        )""",
        """CREATE TABLE findings (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            finding_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            message TEXT NOT NULL,
            line_number INTEGER NOT NULL CHECK (line_number > 0),
            step_path_json TEXT,
            test_id TEXT,
            exit_code INTEGER,
            PRIMARY KEY (investigation_id, finding_id)
        )""",
        """CREATE TABLE evidence_items (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            evidence_id TEXT NOT NULL,
            line_start INTEGER NOT NULL CHECK (line_start > 0),
            line_end INTEGER NOT NULL CHECK (line_end >= line_start),
            step_path_json TEXT,
            excerpt TEXT NOT NULL,
            PRIMARY KEY (investigation_id, evidence_id)
        )""",
        """CREATE TABLE evidence_findings (
            investigation_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            finding_id TEXT NOT NULL,
            PRIMARY KEY (investigation_id, evidence_id, finding_id),
            FOREIGN KEY (investigation_id, evidence_id)
                REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE,
            FOREIGN KEY (investigation_id, finding_id)
                REFERENCES findings(investigation_id, finding_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE repository_contexts (
            investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('not_provided','available','partial','unavailable')),
            repository_path TEXT,
            branch TEXT,
            anchor_commit TEXT,
            is_shallow INTEGER CHECK (is_shallow IN (0,1)),
            workflow_paths_json TEXT NOT NULL DEFAULT '[]',
            warning TEXT
        )""",
        """CREATE TABLE repository_commits (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            commit_sha TEXT NOT NULL,
            short_sha TEXT NOT NULL,
            author_date TEXT NOT NULL,
            redacted_subject TEXT NOT NULL,
            PRIMARY KEY (investigation_id, commit_sha)
        )""",
        """CREATE TABLE changed_files (
            investigation_id TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            change_status TEXT NOT NULL,
            path TEXT NOT NULL,
            previous_path TEXT,
            PRIMARY KEY (investigation_id, commit_sha, ordinal),
            FOREIGN KEY (investigation_id, commit_sha)
                REFERENCES repository_commits(investigation_id, commit_sha) ON DELETE CASCADE
        )""",
        """CREATE TABLE correlations (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            correlation_id TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            basis TEXT NOT NULL,
            strength TEXT NOT NULL CHECK (strength IN ('high','medium','low')),
            hypothesis TEXT NOT NULL,
            commit_sha TEXT,
            path TEXT,
            PRIMARY KEY (investigation_id, correlation_id),
            FOREIGN KEY (investigation_id, commit_sha)
                REFERENCES repository_commits(investigation_id, commit_sha) ON DELETE CASCADE
        )""",
        """CREATE TABLE correlation_evidence (
            investigation_id TEXT NOT NULL,
            correlation_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            PRIMARY KEY (investigation_id, correlation_id, evidence_id),
            FOREIGN KEY (investigation_id, correlation_id)
                REFERENCES correlations(investigation_id, correlation_id) ON DELETE CASCADE,
            FOREIGN KEY (investigation_id, evidence_id)
                REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE diagnoses (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            diagnosis_id TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            category TEXT NOT NULL,
            specificity_tier TEXT NOT NULL,
            evidence_strength TEXT NOT NULL CHECK (evidence_strength IN ('high','medium','low')),
            rationale TEXT NOT NULL,
            rank INTEGER NOT NULL CHECK (rank > 0),
            PRIMARY KEY (investigation_id, diagnosis_id), UNIQUE (investigation_id, rank)
        )""",
        """CREATE TABLE diagnosis_evidence (
            investigation_id TEXT NOT NULL,
            diagnosis_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            PRIMARY KEY (investigation_id, diagnosis_id, evidence_id),
            FOREIGN KEY (investigation_id, diagnosis_id)
                REFERENCES diagnoses(investigation_id, diagnosis_id) ON DELETE CASCADE,
            FOREIGN KEY (investigation_id, evidence_id)
                REFERENCES evidence_items(investigation_id, evidence_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE recommendations (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            recommendation_id TEXT NOT NULL,
            diagnosis_id TEXT,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            action TEXT NOT NULL,
            PRIMARY KEY (investigation_id, recommendation_id), UNIQUE (investigation_id, ordinal),
            FOREIGN KEY (investigation_id, diagnosis_id)
                REFERENCES diagnoses(investigation_id, diagnosis_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE verification_runs (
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
        )""",
        """CREATE TRIGGER investigations_must_start_created
            BEFORE INSERT ON investigations
            WHEN NEW.investigation_status <> 'created'
            BEGIN SELECT RAISE(ABORT, 'investigation must start in created status'); END""",
        """CREATE TRIGGER enforce_investigation_status_transition
            BEFORE UPDATE OF investigation_status ON investigations
            WHEN NOT (
                OLD.investigation_status = NEW.investigation_status OR
                (OLD.investigation_status = 'created' AND NEW.investigation_status = 'processing') OR
                (OLD.investigation_status = 'processing' AND NEW.investigation_status IN ('completed','failed'))
            )
            BEGIN SELECT RAISE(ABORT, 'invalid investigation status transition'); END""",
        """CREATE TRIGGER require_verification_run_for_final_status
            BEFORE UPDATE OF verification_status ON investigations
            WHEN NEW.verification_status <> 'not_run'
             AND NOT EXISTS (
                SELECT 1 FROM verification_runs
                WHERE investigation_id = NEW.investigation_id
                  AND status = NEW.verification_status
             )
            BEGIN SELECT RAISE(ABORT, 'verification status requires a matching recorded run'); END""",
        "CREATE INDEX idx_investigations_created_at ON investigations(created_at)",
        "CREATE INDEX idx_log_inputs_investigation_id ON log_inputs(investigation_id)",
        "CREATE INDEX idx_steps_investigation_id ON steps(investigation_id)",
        "CREATE INDEX idx_findings_investigation_id ON findings(investigation_id)",
        "CREATE INDEX idx_evidence_items_investigation_id ON evidence_items(investigation_id)",
        "CREATE INDEX idx_evidence_findings_investigation_id ON evidence_findings(investigation_id)",
        "CREATE INDEX idx_repository_contexts_investigation_id ON repository_contexts(investigation_id)",
        "CREATE INDEX idx_repository_commits_investigation_id ON repository_commits(investigation_id)",
        "CREATE INDEX idx_changed_files_investigation_id ON changed_files(investigation_id)",
        "CREATE INDEX idx_correlations_investigation_id ON correlations(investigation_id)",
        "CREATE INDEX idx_correlation_evidence_investigation_id ON correlation_evidence(investigation_id)",
        "CREATE INDEX idx_diagnoses_investigation_id ON diagnoses(investigation_id)",
        "CREATE INDEX idx_diagnosis_evidence_investigation_id ON diagnosis_evidence(investigation_id)",
        "CREATE INDEX idx_recommendations_investigation_id ON recommendations(investigation_id)",
        "CREATE INDEX idx_verification_runs_investigation_id ON verification_runs(investigation_id)",
    ),
)

MIGRATION_002 = Migration(
    version=2,
    name="002_verification_runner_fields",
    statements=(
        """CREATE TABLE report_versions (
            investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            schema_version INTEGER NOT NULL CHECK (schema_version IN (3,4))
        )""",
        """CREATE TABLE verification_runs_v2 (
            investigation_id TEXT NOT NULL REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            verification_run_id TEXT NOT NULL,
            check_id TEXT NOT NULL CHECK (check_id IN ('pytest','ruff')),
            argv_json TEXT NOT NULL,
            isolation_mode TEXT NOT NULL CHECK (isolation_mode IN ('container','host_opt_in')),
            approval_source TEXT NOT NULL CHECK (approval_source IN ('interactive','flag')),
            status TEXT NOT NULL CHECK (status IN ('passed','failed','inconclusive')),
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL,
            duration_ms INTEGER NOT NULL CHECK (duration_ms >= 0),
            exit_code INTEGER,
            stdout_excerpt TEXT NOT NULL,
            stderr_excerpt TEXT NOT NULL,
            stdout_truncated INTEGER NOT NULL CHECK (stdout_truncated IN (0,1)),
            stderr_truncated INTEGER NOT NULL CHECK (stderr_truncated IN (0,1)),
            reason_code TEXT CHECK (reason_code IN (
                'check_passed','check_failed','timeout','container_runtime_unavailable',
                'container_image_missing','check_dependency_missing','sandbox_error','runner_error'
            )),
            PRIMARY KEY (investigation_id, verification_run_id)
        )""",
        "DROP TRIGGER require_verification_run_for_final_status",
        """CREATE TRIGGER require_verification_run_for_final_status
            BEFORE UPDATE OF verification_status ON investigations
            WHEN NEW.verification_status <> 'not_run'
             AND NOT EXISTS (
                SELECT 1 FROM verification_runs
                WHERE investigation_id = NEW.investigation_id
                  AND status = NEW.verification_status
             )
             AND NOT EXISTS (
                SELECT 1 FROM verification_runs_v2
                WHERE investigation_id = NEW.investigation_id
                  AND status = NEW.verification_status
             )
            BEGIN SELECT RAISE(ABORT, 'verification status requires a matching recorded run'); END""",
        "CREATE INDEX idx_verification_runs_v2_investigation_id ON verification_runs_v2(investigation_id)",
    ),
)

MIGRATION_003 = Migration(
    version=3,
    name="003_repository_context_details",
    statements=(
        "ALTER TABLE repository_contexts ADD COLUMN detached INTEGER CHECK (detached IN (0,1))",
        "ALTER TABLE repository_contexts ADD COLUMN truncated_history INTEGER NOT NULL DEFAULT 0 CHECK (truncated_history IN (0,1))",
        "ALTER TABLE repository_contexts ADD COLUMN lookback_limit INTEGER NOT NULL DEFAULT 10 CHECK (lookback_limit BETWEEN 1 AND 100)",
        "ALTER TABLE repository_contexts ADD COLUMN reason_code TEXT",
        "ALTER TABLE repository_contexts ADD COLUMN warning_codes_json TEXT NOT NULL DEFAULT '[]'",
        "ALTER TABLE correlations ADD COLUMN relationship TEXT NOT NULL DEFAULT 'hypothesis' CHECK (relationship = 'hypothesis')",
        "ALTER TABLE report_versions RENAME TO report_versions_v2_old",
        """CREATE TABLE report_versions (
            investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            schema_version INTEGER NOT NULL CHECK (schema_version IN (3,4,5))
        )""",
        "INSERT INTO report_versions SELECT investigation_id, schema_version FROM report_versions_v2_old",
        "DROP TABLE report_versions_v2_old",
    ),
)

MIGRATION_004 = Migration(
    version=4,
    name="004_local_model_reasoning",
    statements=(
        """CREATE TABLE local_model_reasoning (
            investigation_id TEXT PRIMARY KEY
                REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
            status TEXT NOT NULL CHECK (status IN (
                'disabled','completed','unavailable','model_missing',
                'timeout','invalid_output','rejected_endpoint',
                'skipped_insufficient_context'
            )),
            model_name TEXT,
            endpoint TEXT,
            context_chars INTEGER NOT NULL DEFAULT 0 CHECK (context_chars >= 0),
            context_truncated INTEGER NOT NULL DEFAULT 0 CHECK (context_truncated IN (0,1)),
            duration_ms INTEGER NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
            explanation TEXT,
            suggested_checks_json TEXT NOT NULL DEFAULT '[]',
            stated_limitations_json TEXT NOT NULL DEFAULT '[]',
            dropped_invalid_citations_count INTEGER NOT NULL DEFAULT 0
                CHECK (dropped_invalid_citations_count >= 0),
            reason_code TEXT
        )""",
        """CREATE TABLE local_model_hypotheses (
            investigation_id TEXT NOT NULL
                REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            source TEXT NOT NULL DEFAULT 'local_model_hypothesis'
                CHECK (source = 'local_model_hypothesis'),
            claim TEXT NOT NULL,
            rationale TEXT NOT NULL,
            evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (investigation_id, ordinal)
        )""",
        "CREATE INDEX idx_local_model_reasoning_investigation_id "
        "ON local_model_reasoning(investigation_id)",
        "CREATE INDEX idx_local_model_hypotheses_investigation_id "
        "ON local_model_hypotheses(investigation_id)",
        "ALTER TABLE report_versions RENAME TO report_versions_v3_old",
        """CREATE TABLE report_versions (
            investigation_id TEXT PRIMARY KEY REFERENCES investigations(investigation_id) ON DELETE CASCADE,
            schema_version INTEGER NOT NULL CHECK (schema_version IN (3,4,5,6))
        )""",
        "INSERT INTO report_versions SELECT investigation_id, schema_version FROM report_versions_v3_old",
        "DROP TABLE report_versions_v3_old",
    ),
)

LATEST_SCHEMA_VERSION = MIGRATION_004.version
MIGRATIONS = (MIGRATION_001, MIGRATION_002, MIGRATION_003, MIGRATION_004)


def apply_migration(connection, migration: Migration) -> None:
    """Apply one numbered migration and its tracking row atomically."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        for statement in migration.statements:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) "
            "VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now'))",
            (migration.version, migration.name),
        )
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise

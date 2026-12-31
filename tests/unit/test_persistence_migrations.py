import sqlite3

import pytest

from investigator.persistence.schema import (
    MIGRATION_001,
    MIGRATION_002,
    Migration,
    apply_migration,
)
from investigator.persistence.store import (
    InvalidDatabase,
    UnsupportedSchemaVersion,
    initialize,
)

EXPECTED_TABLES = {
    "schema_migrations",
    "investigations",
    "log_inputs",
    "steps",
    "findings",
    "evidence_items",
    "evidence_findings",
    "repository_contexts",
    "repository_commits",
    "changed_files",
    "correlations",
    "correlation_evidence",
    "diagnoses",
    "diagnosis_evidence",
    "recommendations",
    "verification_runs",
    "verification_runs_v2",
    "report_versions",
    "local_model_reasoning",
    "local_model_hypotheses",
}


def test_initialize_creates_all_v1_tables(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert EXPECTED_TABLES <= tables
        rows = connection.execute(
            "SELECT version, name FROM schema_migrations"
        ).fetchall()
        assert [(row["version"], row["name"]) for row in rows] == [
            (1, "001_initial_schema"),
            (2, "002_verification_runner_fields"),
            (3, "003_repository_context_details"),
            (4, "004_local_model_reasoning"),
        ]
    finally:
        connection.close()


def test_initialize_is_idempotent(tmp_path) -> None:
    database = tmp_path / "investigations.db"
    first = initialize(database)
    first.close()
    second = initialize(database)
    try:
        assert (
            second.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 4
        )
    finally:
        second.close()


def test_connections_enable_foreign_keys(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


def test_newer_schema_version_is_rejected_without_changes(tmp_path) -> None:
    database = tmp_path / "newer.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE schema_migrations "
            "(version INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, "
            "applied_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO schema_migrations VALUES "
            "(5, '005_future', '2030-01-01T00:00:00+00:00')"
        )

    with pytest.raises(UnsupportedSchemaVersion):
        initialize(database)

    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall() == [(5,)]
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name = 'investigations'"
            ).fetchone()
            is None
        )


def test_unrelated_database_is_rejected(tmp_path) -> None:
    database = tmp_path / "unrelated.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")

    with pytest.raises(InvalidDatabase):
        initialize(database)


def test_corrupt_database_is_rejected(tmp_path) -> None:
    database = tmp_path / "corrupt.db"
    database.write_bytes(b"not a sqlite database")

    with pytest.raises(InvalidDatabase):
        initialize(database)


def test_failed_migration_rolls_back_ddl_and_version() -> None:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    migration = Migration(
        version=1,
        name="001_broken_test",
        statements=("CREATE TABLE transient_table (value TEXT)", "INVALID SQL"),
    )
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migration(connection, migration)
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'transient_table'"
            ).fetchone()
            is None
        )
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'schema_migrations'"
            ).fetchone()
            is None
        )
    finally:
        connection.close()


def test_non_not_run_status_requires_matching_run(tmp_path) -> None:
    connection = initialize(tmp_path / "investigations.db")
    try:
        connection.execute(
            """INSERT INTO investigations (
                   investigation_id, created_at, updated_at, investigation_status,
                   diagnosis_status, verification_status, report_schema_version
               ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                "inv-1",
                "2026-12-30T00:00:00+00:00",
                "2026-12-30T00:00:00+00:00",
                "created",
                "unknown",
                "not_run",
                3,
            ),
        )
        with pytest.raises(sqlite3.IntegrityError, match="matching recorded run"):
            connection.execute(
                "UPDATE investigations SET verification_status = 'passed' "
                "WHERE investigation_id = 'inv-1'"
            )
    finally:
        connection.close()


def test_phase6_migration_preserves_legacy_phase5_run_rows() -> None:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        apply_migration(connection, MIGRATION_001)
        connection.execute(
            "INSERT INTO investigations VALUES (?, ?, ?, NULL, NULL, NULL, NULL, "
            "'created', 'unknown', 'not_run', 3)",
            ("legacy", "2026-12-30T00:00:00+00:00", "2026-12-30T00:00:00+00:00"),
        )
        connection.execute(
            "INSERT INTO verification_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "legacy",
                "legacy-run",
                "inconclusive",
                "pytest",
                "[]",
                "2026-12-30T00:00:00+00:00",
                None,
                None,
                "old-shape fixture",
            ),
        )
        apply_migration(connection, MIGRATION_002)

        assert (
            connection.execute(
                "SELECT count(*) FROM verification_runs "
                "WHERE verification_run_id = 'legacy-run'"
            ).fetchone()[0]
            == 1
        )
        assert (
            connection.execute("SELECT count(*) FROM verification_runs_v2").fetchone()[
                0
            ]
            == 0
        )
    finally:
        connection.close()


def test_phase4_migration_adds_context_details_and_v5_reports(tmp_path):
    connection = initialize(tmp_path / "phase4.db")
    try:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(repository_contexts)")
        }
        assert {
            "detached",
            "truncated_history",
            "lookback_limit",
            "reason_code",
            "warning_codes_json",
        } <= columns
        version_sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='report_versions'"
        ).fetchone()[0]
        assert "5" in version_sql
        correlation_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(correlations)")
        }
        assert "relationship" in correlation_columns
    finally:
        connection.close()

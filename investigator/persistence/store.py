"""Transactional SQLite storage for versioned investigation reports."""

import json
import sqlite3
from pathlib import Path

from investigator.input_model import (
    InvestigationInputV1,
    LogInputV1,
    RedactionSpanV1,
    RunMetadataV1,
)
from investigator.persistence.schema import (
    LATEST_SCHEMA_VERSION,
    MIGRATIONS,
    Migration,
    apply_migration,
)
from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
    ModelHypothesisV1,
)
from investigator.redaction import redact_secrets
from investigator.report_model import (
    ChangedFileV1,
    CommitSummaryV1,
    CorrelationResultV1,
    DiagnosisV2,
    InvestigationReportV3,
    InvestigationReportV4,
    InvestigationReportV5,
    InvestigationReportV6,
    InvestigationV1,
    LifecycleStatusV1,
    RecommendationV1,
    RepositoryContextV1,
    UnknownOutcomeV2,
    VerificationRunV1,
)
from investigator.repository_model import ChangedFileStatus as GitChangedFileStatus
from investigator.repository_model import ChangedFileV1 as GitChangedFileV1
from investigator.repository_model import CommitSummaryV1 as GitCommitSummaryV1
from investigator.repository_model import CorrelationResultV1 as GitCorrelationResultV1
from investigator.repository_model import (
    RepositoryContextStatus as GitRepositoryContextStatus,
)
from investigator.repository_model import RepositoryContextV1 as GitRepositoryContextV1
from investigator.repository_model import (
    RepositoryReasonCode as GitRepositoryReasonCode,
)
from investigator.result_model import (
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FailureCategory,
    FindingKind,
    NormalizedLogV1,
    SpecificityTier,
    StepSpanV1,
)
from investigator.verification.models import VerificationRunV2

DEFAULT_DATABASE_PATH = Path(".investigator") / "investigations.db"


class StorageError(Exception):
    """A safe, user-facing persistence failure."""


class InvalidDatabase(StorageError):
    """The selected file is not a compatible SQLite application database."""


class UnsupportedSchemaVersion(StorageError):
    """The selected database was created by a newer application schema."""


def _safe(value: str | None) -> str | None:
    if value is None:
        return None
    return redact_secrets(value).text


def _json_path(path: tuple[str, ...] | None) -> str | None:
    if path is None:
        return None
    return json.dumps([_safe(item) for item in path], ensure_ascii=False)


def _parse_path(value: str | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    return tuple(json.loads(value))


def _span_to_json(span: RedactionSpanV1) -> dict[str, object]:
    return {
        "type": span.type,
        "start_offset": span.start_offset,
        "end_offset": span.end_offset,
        "line_number": span.line_number,
    }


def initialize(path: str | Path | None = None) -> sqlite3.Connection:
    """Open a database, enable foreign keys, and apply pending migrations."""
    database = Path(path) if path is not None else DEFAULT_DATABASE_PATH
    try:
        database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        _initialize_schema(connection)
        return connection
    except (InvalidDatabase, UnsupportedSchemaVersion):
        if "connection" in locals():
            connection.close()
        raise
    except sqlite3.DatabaseError as error:
        if "connection" in locals():
            connection.close()
        if "not a database" in str(error).lower():
            raise InvalidDatabase("invalid database file") from error
        raise StorageError("could not initialize database") from error
    except OSError as error:
        if "connection" in locals():
            connection.close()
        raise StorageError("could not initialize database") from error


def _initialize_schema(connection: sqlite3.Connection) -> None:
    tables = {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    }
    if "schema_migrations" not in tables:
        if tables:
            raise InvalidDatabase("database has no schema migration history")
        for migration in MIGRATIONS:
            apply_migration(connection, migration)
        return

    try:
        versions = connection.execute(
            "SELECT version, name FROM schema_migrations ORDER BY version"
        ).fetchall()
    except sqlite3.DatabaseError as error:
        raise InvalidDatabase("invalid schema migration history") from error
    if not versions:
        raise InvalidDatabase("database has empty schema migration history")
    current_version = versions[-1]["version"]
    if current_version > LATEST_SCHEMA_VERSION:
        raise UnsupportedSchemaVersion(
            f"database schema {current_version} is newer than supported schema "
            f"{LATEST_SCHEMA_VERSION}"
        )
    applied = {row["version"]: row["name"] for row in versions}
    for migration in MIGRATIONS:
        if migration.version in applied:
            if applied[migration.version] != migration.name:
                raise InvalidDatabase("schema migration name does not match version")
            continue
        if migration.version != current_version + 1:
            raise InvalidDatabase("database schema migration history has a gap")
        apply_migration(connection, migration)
        current_version = migration.version


def apply_pending_migrations(
    connection: sqlite3.Connection, migrations: tuple[Migration, ...] = MIGRATIONS
) -> None:
    """Apply pending migrations in order, rejecting newer schema versions."""
    for migration in migrations:
        present = connection.execute(
            "SELECT name FROM schema_migrations WHERE version = ?",
            (migration.version,),
        ).fetchone()
        if present is not None:
            if present["name"] != migration.name:
                raise InvalidDatabase("schema migration name does not match version")
            continue
        apply_migration(connection, migration)


def _report_values(report: InvestigationReportV3) -> dict[str, object]:
    """Sanitize free-text report values before they cross the DB boundary."""
    log_text = _safe(report.input.log.redacted_text) or ""
    matching_text = _safe(report.normalized_log.matching_text) or ""
    display_text = _safe(report.normalized_log.display_text) or ""
    spans = report.input.log.redactions
    new_spans = redact_secrets(report.input.log.redacted_text).spans
    if new_spans:
        spans = new_spans
    input_value = InvestigationInputV1(
        log=LogInputV1(
            source=report.input.log.source,
            source_path=_safe(report.input.log.source_path),
            format=report.input.log.format,
            redacted_text=log_text,
            redactions=spans,
        ),
        repository_path=_safe(report.input.repository_path),
        metadata=RunMetadataV1(
            job=_safe(report.input.metadata.job),
            step=_safe(report.input.metadata.step),
            commit=_safe(report.input.metadata.commit),
        ),
    )
    return {
        "input": input_value,
        "normalized_log": NormalizedLogV1(
            display_text=display_text,
            matching_text=matching_text,
            line_count=report.normalized_log.line_count,
        ),
    }


def save_report(
    connection: sqlite3.Connection,
    report: (
        InvestigationReportV3
        | InvestigationReportV4
        | InvestigationReportV5
        | InvestigationReportV6
    ),
) -> None:
    """Persist a complete report atomically, storing sanitized free text."""
    safe = _report_values(report)
    safe_input: InvestigationInputV1 = safe["input"]  # type: ignore[assignment]
    normalized: NormalizedLogV1 = safe["normalized_log"]  # type: ignore[assignment]
    investigation_id = report.investigation.investigation_id
    if isinstance(report, InvestigationReportV6):
        schema_version = 6
    elif isinstance(report, InvestigationReportV5):
        schema_version = 5
    else:
        schema_version = 3
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """INSERT INTO investigations (
                   investigation_id, created_at, updated_at, input_repository_path,
                   input_job, input_step, input_commit_ref, investigation_status,
                   diagnosis_status, verification_status, report_schema_version
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 'created', ?, 'not_run', 3)""",
            (
                investigation_id,
                report.investigation.created_at,
                report.investigation.updated_at,
                safe_input.repository_path,
                safe_input.metadata.job,
                safe_input.metadata.step,
                safe_input.metadata.commit,
                report.lifecycle.diagnosis_status,
            ),
        )
        connection.execute(
            "UPDATE investigations SET investigation_status = 'processing' "
            "WHERE investigation_id = ?",
            (investigation_id,),
        )
        connection.execute(
            "INSERT INTO report_versions VALUES (?, ?)",
            (investigation_id, schema_version),
        )
        connection.execute(
            "INSERT INTO log_inputs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                investigation_id,
                safe_input.log.source,
                safe_input.log.source_path,
                safe_input.log.format,
                safe_input.log.redacted_text,
                json.dumps([_span_to_json(item) for item in safe_input.log.redactions]),
                normalized.display_text,
                normalized.matching_text,
                normalized.line_count,
            ),
        )
        for ordinal, item in enumerate(report.steps):
            connection.execute(
                "INSERT INTO steps VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    f"{investigation_id}:step:{ordinal}",
                    investigation_id,
                    ordinal,
                    _json_path(item.step_path),
                    item.start_line,
                    item.end_line,
                    int(item.closed),
                ),
            )
        for item in report.findings:
            connection.execute(
                "INSERT INTO findings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    investigation_id,
                    item.finding_id,
                    item.kind.value,
                    _safe(item.message),
                    item.line_number,
                    _json_path(item.step_path),
                    _safe(item.test_id),
                    item.exit_code,
                ),
            )
        for item in report.evidence:
            connection.execute(
                "INSERT INTO evidence_items VALUES (?, ?, ?, ?, ?, ?)",
                (
                    investigation_id,
                    item.evidence_id,
                    item.line_start,
                    item.line_end,
                    _json_path(item.step_path),
                    _safe(item.excerpt),
                ),
            )
            for finding_id in item.finding_ids:
                connection.execute(
                    "INSERT INTO evidence_findings VALUES (?, ?, ?)",
                    (investigation_id, item.evidence_id, finding_id),
                )

        safe_commit_ids: dict[str, str] = {}
        context = report.repository_context
        if context is not None:
            repo_path = getattr(context, "repo_path", None) or getattr(
                context, "repository_path", None
            )
            anchor = getattr(context, "anchor_commit_sha", None) or getattr(
                context, "anchor_commit", None
            )
            is_shallow = getattr(context, "shallow", None)
            if is_shallow is None:
                is_shallow = getattr(context, "is_shallow", None)
            workflow_paths = getattr(context, "workflow_files", None)
            if workflow_paths is None:
                workflow_paths = getattr(context, "workflow_paths", ())
            reason = getattr(context, "reason_code", None)
            warnings = getattr(context, "warning_codes", ())
            connection.execute(
                """INSERT INTO repository_contexts (
                       investigation_id, status, repository_path, branch, anchor_commit,
                       is_shallow, workflow_paths_json, warning, detached,
                       truncated_history, lookback_limit, reason_code,
                       warning_codes_json
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    investigation_id,
                    getattr(context.status, "value", context.status),
                    _safe(repo_path),
                    _safe(context.branch),
                    _safe(anchor),
                    None if is_shallow is None else int(is_shallow),
                    json.dumps([_safe(path) for path in workflow_paths]),
                    _safe(getattr(context, "warning", None)),
                    None
                    if getattr(context, "detached", None) is None
                    else int(context.detached),
                    int(getattr(context, "truncated_history", False)),
                    getattr(context, "lookback_limit", 10),
                    getattr(reason, "value", reason),
                    json.dumps([getattr(item, "value", item) for item in warnings]),
                ),
            )
            for commit in context.commits:
                safe_sha = _safe(commit.commit_sha) or ""
                safe_commit_ids[commit.commit_sha] = safe_sha
                connection.execute(
                    "INSERT INTO repository_commits VALUES (?, ?, ?, ?, ?)",
                    (
                        investigation_id,
                        safe_sha,
                        _safe(commit.short_sha),
                        commit.author_date,
                        _safe(commit.subject),
                    ),
                )
                for ordinal, changed in enumerate(commit.changed_files):
                    connection.execute(
                        "INSERT INTO changed_files VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            investigation_id,
                            safe_sha,
                            ordinal,
                            _safe(getattr(changed.status, "value", changed.status)),
                            _safe(changed.path),
                            _safe(changed.previous_path),
                        ),
                    )
        for item in report.correlations:
            safe_sha = (
                safe_commit_ids.get(item.commit_sha, _safe(item.commit_sha))
                if item.commit_sha is not None
                else None
            )
            connection.execute(
                """INSERT INTO correlations (
                       investigation_id, correlation_id, rule_id, basis, strength,
                       hypothesis, commit_sha, path, relationship
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    investigation_id,
                    item.correlation_id,
                    item.rule_id,
                    _safe(item.basis),
                    item.strength.value,
                    _safe(item.hypothesis),
                    safe_sha,
                    _safe(
                        getattr(item, "file_path", None) or getattr(item, "path", None)
                    ),
                    getattr(item, "relationship", "hypothesis"),
                ),
            )
            for evidence_id in item.evidence_ids:
                connection.execute(
                    "INSERT INTO correlation_evidence VALUES (?, ?, ?)",
                    (investigation_id, item.correlation_id, evidence_id),
                )

        diagnosis_ids: set[str] = set()
        for item in report.diagnoses:
            diagnosis_ids.add(item.diagnosis_id)
            connection.execute(
                "INSERT INTO diagnoses VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    investigation_id,
                    item.diagnosis_id,
                    item.rule_id,
                    item.category.value,
                    item.specificity_tier.value,
                    item.evidence_strength.value,
                    _safe(item.rationale),
                    item.rank,
                ),
            )
            for evidence_id in item.evidence_ids:
                connection.execute(
                    "INSERT INTO diagnosis_evidence VALUES (?, ?, ?)",
                    (investigation_id, item.diagnosis_id, evidence_id),
                )
        if report.unknown_outcome is not None:
            unknown_id = "unknown-outcome"
            connection.execute(
                "INSERT INTO diagnoses VALUES (?, ?, ?, 'unknown', 'unknown', ?, ?, ?)",
                (
                    investigation_id,
                    unknown_id,
                    report.unknown_outcome.rule_id,
                    report.unknown_outcome.evidence_strength.value,
                    _safe(report.unknown_outcome.rationale),
                    max((item.rank for item in report.diagnoses), default=0) + 1,
                ),
            )
            diagnosis_ids.add(unknown_id)
            for evidence_id in report.unknown_outcome.evidence_ids:
                connection.execute(
                    "INSERT INTO diagnosis_evidence VALUES (?, ?, ?)",
                    (investigation_id, unknown_id, evidence_id),
                )
        for item in report.recommendations:
            if item.diagnosis_id is not None and item.diagnosis_id not in diagnosis_ids:
                raise StorageError("recommendation references an unknown diagnosis")
            connection.execute(
                "INSERT INTO recommendations VALUES (?, ?, ?, ?, ?)",
                (
                    investigation_id,
                    item.recommendation_id,
                    item.diagnosis_id,
                    item.ordinal,
                    _safe(item.action),
                ),
            )
        for item in report.verification_runs:
            connection.execute(
                "INSERT INTO verification_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    investigation_id,
                    item.verification_run_id,
                    item.status,
                    _safe(item.check_name),
                    json.dumps([_safe(arg) for arg in item.command]),
                    item.started_at,
                    item.finished_at,
                    item.exit_code,
                    _safe(item.redacted_output),
                ),
            )
        if isinstance(report, InvestigationReportV6):
            reasoning = report.local_model_reasoning
            connection.execute(
                """INSERT INTO local_model_reasoning (
                       investigation_id, enabled, status, model_name, endpoint,
                       context_chars, context_truncated, duration_ms, explanation,
                       suggested_checks_json, stated_limitations_json,
                       dropped_invalid_citations_count, reason_code
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    investigation_id,
                    int(reasoning.enabled),
                    reasoning.status.value,
                    _safe(reasoning.model_name),
                    _safe(reasoning.endpoint),
                    reasoning.context_chars,
                    int(reasoning.context_truncated),
                    reasoning.duration_ms,
                    _safe(reasoning.explanation),
                    json.dumps(
                        [_safe(item) for item in reasoning.suggested_checks],
                        ensure_ascii=False,
                    ),
                    json.dumps(
                        [_safe(item) for item in reasoning.stated_limitations],
                        ensure_ascii=False,
                    ),
                    reasoning.dropped_invalid_citations_count,
                    reasoning.reason_code.value
                    if reasoning.reason_code is not None
                    else None,
                ),
            )
            for ordinal, hyp in enumerate(reasoning.hypotheses):
                connection.execute(
                    """INSERT INTO local_model_hypotheses (
                           investigation_id, ordinal, source, claim,
                           rationale, evidence_ids_json
                       ) VALUES (?, ?, 'local_model_hypothesis', ?, ?, ?)""",
                    (
                        investigation_id,
                        ordinal,
                        _safe(hyp.claim),
                        _safe(hyp.rationale),
                        json.dumps(list(hyp.evidence_ids), ensure_ascii=False),
                    ),
                )
        connection.execute(
            "UPDATE investigations SET verification_status = ? "
            "WHERE investigation_id = ?",
            (report.lifecycle.verification_status, investigation_id),
        )
        connection.execute(
            "UPDATE investigations SET investigation_status = ?, updated_at = ? "
            "WHERE investigation_id = ?",
            (
                report.lifecycle.investigation_status,
                report.investigation.updated_at,
                investigation_id,
            ),
        )
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def load_report(
    connection: sqlite3.Connection, investigation_id: str
) -> (
    InvestigationReportV3
    | InvestigationReportV4
    | InvestigationReportV5
    | InvestigationReportV6
    | None
):
    """Reconstruct a report from normalized rows, without a JSON snapshot."""
    root = connection.execute(
        "SELECT * FROM investigations WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()
    if root is None:
        return None
    log = connection.execute(
        "SELECT * FROM log_inputs WHERE investigation_id = ?", (investigation_id,)
    ).fetchone()
    if log is None:
        raise StorageError("investigation is missing its log input")
    redactions = tuple(
        RedactionSpanV1(**span) for span in json.loads(log["redactions_json"])
    )
    input_value = InvestigationInputV1(
        log=LogInputV1(
            source=log["source"],
            source_path=log["source_path"],
            format=log["log_format"],
            redacted_text=log["redacted_text"],
            redactions=redactions,
        ),
        repository_path=root["input_repository_path"],
        metadata=RunMetadataV1(
            job=root["input_job"],
            step=root["input_step"],
            commit=root["input_commit_ref"],
        ),
    )
    steps = tuple(
        StepSpanV1(
            step_path=tuple(json.loads(row["step_path_json"])),
            start_line=row["start_line"],
            end_line=row["end_line"],
            closed=bool(row["closed"]),
        )
        for row in connection.execute(
            "SELECT * FROM steps WHERE investigation_id = ? ORDER BY ordinal",
            (investigation_id,),
        )
    )
    findings = tuple(
        ExtractedFindingV1(
            finding_id=row["finding_id"],
            kind=FindingKind(row["kind"]),
            message=row["message"],
            line_number=row["line_number"],
            step_path=_parse_path(row["step_path_json"]),
            test_id=row["test_id"],
            exit_code=row["exit_code"],
        )
        for row in connection.execute(
            "SELECT * FROM findings WHERE investigation_id = ? "
            "ORDER BY line_number, finding_id",
            (investigation_id,),
        )
    )
    evidence_rows = connection.execute(
        "SELECT * FROM evidence_items WHERE investigation_id = ? "
        "ORDER BY line_start, evidence_id",
        (investigation_id,),
    ).fetchall()
    evidence = tuple(
        EvidenceItemV1(
            evidence_id=row["evidence_id"],
            line_start=row["line_start"],
            line_end=row["line_end"],
            step_path=_parse_path(row["step_path_json"]),
            excerpt=row["excerpt"],
            finding_ids=tuple(
                item["finding_id"]
                for item in connection.execute(
                    "SELECT finding_id FROM evidence_findings "
                    "WHERE investigation_id = ? AND evidence_id = ? "
                    "ORDER BY finding_id",
                    (investigation_id, row["evidence_id"]),
                )
            ),
        )
        for row in evidence_rows
    )
    context = _load_repository_context(connection, investigation_id)
    correlations = _load_correlations(connection, investigation_id)
    diagnosis_rows = connection.execute(
        "SELECT * FROM diagnoses WHERE investigation_id = ? ORDER BY rank",
        (investigation_id,),
    ).fetchall()
    diagnoses: list[DiagnosisV2] = []
    unknown: UnknownOutcomeV2 | None = None
    for row in diagnosis_rows:
        evidence_ids = tuple(
            item["evidence_id"]
            for item in connection.execute(
                "SELECT evidence_id FROM diagnosis_evidence "
                "WHERE investigation_id = ? AND diagnosis_id = ? ORDER BY evidence_id",
                (investigation_id, row["diagnosis_id"]),
            )
        )
        if row["category"] == FailureCategory.UNKNOWN.value:
            unknown = UnknownOutcomeV2(
                rule_id=row["rule_id"],
                category="unknown",
                rationale=row["rationale"],
                evidence_ids=evidence_ids,
                evidence_strength=EvidenceStrength(row["evidence_strength"]),
            )
        else:
            diagnoses.append(
                DiagnosisV2(
                    diagnosis_id=row["diagnosis_id"],
                    rule_id=row["rule_id"],
                    category=FailureCategory(row["category"]),
                    specificity_tier=SpecificityTier(row["specificity_tier"]),
                    evidence_strength=EvidenceStrength(row["evidence_strength"]),
                    rationale=row["rationale"],
                    evidence_ids=evidence_ids,
                    rank=row["rank"],
                )
            )
    recommendations = tuple(
        RecommendationV1(
            recommendation_id=row["recommendation_id"],
            diagnosis_id=row["diagnosis_id"],
            ordinal=row["ordinal"],
            action=row["action"],
        )
        for row in connection.execute(
            "SELECT * FROM recommendations WHERE investigation_id = ? ORDER BY ordinal",
            (investigation_id,),
        )
    )
    runs = tuple(
        VerificationRunV1(
            verification_run_id=row["verification_run_id"],
            status=row["status"],
            check_name=row["check_name"],
            command=tuple(json.loads(row["command_json"])),
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            exit_code=row["exit_code"],
            redacted_output=row["redacted_output"],
        )
        for row in connection.execute(
            "SELECT * FROM verification_runs WHERE investigation_id = ? "
            "ORDER BY started_at, verification_run_id",
            (investigation_id,),
        )
    )
    normalized = NormalizedLogV1(
        display_text=log["display_text"],
        matching_text=log["matching_text"],
        line_count=log["line_count"],
    )
    report = InvestigationReportV3(
        investigation=InvestigationV1(
            investigation_id=root["investigation_id"],
            created_at=root["created_at"],
            updated_at=root["updated_at"],
        ),
        input=input_value,
        normalized_log=normalized,
        steps=steps,
        findings=findings,
        evidence=evidence,
        repository_context=context,
        correlations=correlations,
        diagnoses=tuple(diagnoses),
        unknown_outcome=unknown,
        recommendations=recommendations,
        lifecycle=LifecycleStatusV1(
            investigation_status=root["investigation_status"],
            diagnosis_status=root["diagnosis_status"],
            verification_status=root["verification_status"],
        ),
        verification_runs=runs,
    )
    version_row = connection.execute(
        "SELECT schema_version FROM report_versions WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()
    if version_row is None or version_row["schema_version"] == 3:
        return report
    report_v4 = InvestigationReportV4(
        base=report,
        verification_runs_v2=load_verification_runs_v2(connection, investigation_id),
    )
    if version_row["schema_version"] == 4:
        return report_v4
    git_context = _load_git_repository_context(connection, investigation_id)
    git_correlations = tuple(
        GitCorrelationResultV1(
            correlation_id=item.correlation_id,
            rule_id=item.rule_id,
            relationship="hypothesis",
            basis=item.basis,
            evidence_ids=item.evidence_ids,
            commit_sha=item.commit_sha,
            file_path=item.path,
            strength=item.strength,
            hypothesis=item.hypothesis,
        )
        for item in correlations
    )
    report_v5 = InvestigationReportV5(
        base=report_v4,
        repository_context=git_context
        or GitRepositoryContextV1(status=GitRepositoryContextStatus.NOT_PROVIDED),
        correlations=git_correlations,
    )
    if version_row["schema_version"] == 5:
        return report_v5
    reasoning = _load_local_model_reasoning(connection, investigation_id)
    return InvestigationReportV6(base=report_v5, local_model_reasoning=reasoning)


def save_verification_run_v2(
    connection: sqlite3.Connection, run: VerificationRunV2
) -> None:
    """Save a redacted Phase 6 run and atomically update report status/version."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "INSERT INTO verification_runs_v2 VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.investigation_id,
                run.verification_run_id,
                run.check_id,
                json.dumps([_safe(arg) for arg in run.argv]),
                run.isolation_mode,
                run.approval_source,
                run.status,
                run.started_at,
                run.finished_at,
                run.duration_ms,
                run.exit_code,
                _safe(run.stdout_excerpt),
                _safe(run.stderr_excerpt),
                int(run.stdout_truncated),
                int(run.stderr_truncated),
                run.reason_code,
            ),
        )
        connection.execute(
            "UPDATE investigations SET verification_status = ?, updated_at = ? "
            "WHERE investigation_id = ?",
            (run.status, run.finished_at, run.investigation_id),
        )
        version_row = connection.execute(
            "SELECT schema_version FROM report_versions WHERE investigation_id = ?",
            (run.investigation_id,),
        ).fetchone()
        existing = version_row["schema_version"] if version_row else 4
        schema_version = max(4, existing)
        connection.execute(
            "INSERT INTO report_versions (investigation_id, schema_version) "
            "VALUES (?, ?) ON CONFLICT(investigation_id) DO UPDATE "
            "SET schema_version = excluded.schema_version",
            (run.investigation_id, schema_version),
        )
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def load_verification_runs_v2(
    connection: sqlite3.Connection, investigation_id: str
) -> tuple[VerificationRunV2, ...]:
    return tuple(
        VerificationRunV2(
            verification_run_id=row["verification_run_id"],
            investigation_id=row["investigation_id"],
            check_id=row["check_id"],
            argv=tuple(json.loads(row["argv_json"])),
            isolation_mode=row["isolation_mode"],
            approval_source=row["approval_source"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            duration_ms=row["duration_ms"],
            exit_code=row["exit_code"],
            status=row["status"],
            stdout_excerpt=row["stdout_excerpt"],
            stderr_excerpt=row["stderr_excerpt"],
            stdout_truncated=bool(row["stdout_truncated"]),
            stderr_truncated=bool(row["stderr_truncated"]),
            reason_code=row["reason_code"],
        )
        for row in connection.execute(
            "SELECT * FROM verification_runs_v2 WHERE investigation_id = ? "
            "ORDER BY started_at, verification_run_id",
            (investigation_id,),
        )
    )


def _load_repository_context(
    connection: sqlite3.Connection, investigation_id: str
) -> RepositoryContextV1 | None:
    row = connection.execute(
        "SELECT * FROM repository_contexts WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()
    if row is None:
        return None
    commits: list[CommitSummaryV1] = []
    for commit in connection.execute(
        "SELECT * FROM repository_commits WHERE investigation_id = ? "
        "ORDER BY author_date, commit_sha",
        (investigation_id,),
    ):
        changed = tuple(
            ChangedFileV1(
                status=item["change_status"],
                path=item["path"],
                previous_path=item["previous_path"],
            )
            for item in connection.execute(
                "SELECT * FROM changed_files WHERE investigation_id = ? "
                "AND commit_sha = ? ORDER BY ordinal",
                (investigation_id, commit["commit_sha"]),
            )
        )
        commits.append(
            CommitSummaryV1(
                commit_sha=commit["commit_sha"],
                short_sha=commit["short_sha"],
                author_date=commit["author_date"],
                subject=commit["redacted_subject"],
                changed_files=changed,
            )
        )
    return RepositoryContextV1(
        status=row["status"],
        repository_path=row["repository_path"],
        branch=row["branch"],
        anchor_commit=row["anchor_commit"],
        is_shallow=None if row["is_shallow"] is None else bool(row["is_shallow"]),
        workflow_paths=tuple(json.loads(row["workflow_paths_json"])),
        commits=tuple(commits),
        warning=row["warning"],
    )


def _load_git_repository_context(
    connection: sqlite3.Connection, investigation_id: str
) -> GitRepositoryContextV1 | None:
    row = connection.execute(
        "SELECT * FROM repository_contexts WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()
    if row is None:
        return None
    commits: list[GitCommitSummaryV1] = []
    for commit in connection.execute(
        "SELECT * FROM repository_commits WHERE investigation_id = ? "
        "ORDER BY author_date DESC, commit_sha",
        (investigation_id,),
    ):
        changed = tuple(
            GitChangedFileV1(
                status=GitChangedFileStatus(item["change_status"]),
                path=item["path"],
                previous_path=item["previous_path"],
            )
            for item in connection.execute(
                "SELECT * FROM changed_files WHERE investigation_id = ? "
                "AND commit_sha = ? ORDER BY ordinal",
                (investigation_id, commit["commit_sha"]),
            )
        )
        commits.append(
            GitCommitSummaryV1(
                commit_sha=commit["commit_sha"],
                short_sha=commit["short_sha"],
                author_date=commit["author_date"],
                subject=commit["redacted_subject"],
                changed_files=changed,
            )
        )
    try:
        reason = (
            GitRepositoryReasonCode(row["reason_code"]) if row["reason_code"] else None
        )
    except ValueError:
        reason = None
    warnings = []
    for value in json.loads(row["warning_codes_json"] or "[]"):
        try:
            warnings.append(GitRepositoryReasonCode(value))
        except ValueError:
            continue
    try:
        status = GitRepositoryContextStatus(row["status"])
    except ValueError:
        status = GitRepositoryContextStatus.UNAVAILABLE
    return GitRepositoryContextV1(
        status=status,
        repo_path=row["repository_path"],
        branch=row["branch"],
        detached=None if row["detached"] is None else bool(row["detached"]),
        shallow=None if row["is_shallow"] is None else bool(row["is_shallow"]),
        truncated_history=bool(row["truncated_history"]),
        anchor_commit_sha=row["anchor_commit"],
        lookback_limit=row["lookback_limit"],
        commits=tuple(commits),
        workflow_files=tuple(json.loads(row["workflow_paths_json"])),
        reason_code=reason,
        warning_codes=tuple(warnings),
    )


def _load_correlations(
    connection: sqlite3.Connection, investigation_id: str
) -> tuple[CorrelationResultV1, ...]:
    result: list[CorrelationResultV1] = []
    for row in connection.execute(
        "SELECT * FROM correlations WHERE investigation_id = ? ORDER BY correlation_id",
        (investigation_id,),
    ):
        evidence_ids = tuple(
            item["evidence_id"]
            for item in connection.execute(
                "SELECT evidence_id FROM correlation_evidence "
                "WHERE investigation_id = ? AND correlation_id = ? "
                "ORDER BY evidence_id",
                (investigation_id, row["correlation_id"]),
            )
        )
        result.append(
            CorrelationResultV1(
                correlation_id=row["correlation_id"],
                rule_id=row["rule_id"],
                basis=row["basis"],
                strength=EvidenceStrength(row["strength"]),
                hypothesis=row["hypothesis"],
                evidence_ids=evidence_ids,
                commit_sha=row["commit_sha"],
                path=row["path"],
            )
        )
    return tuple(result)


def _load_local_model_reasoning(
    connection: sqlite3.Connection, investigation_id: str
) -> LocalModelReasoningV1:
    row = connection.execute(
        "SELECT * FROM local_model_reasoning WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()
    if row is None:
        return LocalModelReasoningV1(
            enabled=False,
            status=LocalModelStatus.DISABLED,
            reason_code=LocalModelReasonCode.FLAG_DISABLED,
        )
    hypotheses = tuple(
        ModelHypothesisV1(
            claim=item["claim"],
            rationale=item["rationale"],
            evidence_ids=tuple(json.loads(item["evidence_ids_json"] or "[]")),
            source="local_model_hypothesis",
        )
        for item in connection.execute(
            "SELECT * FROM local_model_hypotheses "
            "WHERE investigation_id = ? ORDER BY ordinal",
            (investigation_id,),
        )
    )
    try:
        status = LocalModelStatus(row["status"])
    except ValueError:
        status = LocalModelStatus.INVALID_OUTPUT
    reason_code = None
    if row["reason_code"] is not None:
        try:
            reason_code = LocalModelReasonCode(row["reason_code"])
        except ValueError:
            reason_code = None
    return LocalModelReasoningV1(
        enabled=bool(row["enabled"]),
        status=status,
        model_name=row["model_name"],
        endpoint=row["endpoint"],
        context_chars=row["context_chars"],
        context_truncated=bool(row["context_truncated"]),
        duration_ms=row["duration_ms"],
        explanation=row["explanation"],
        hypotheses=hypotheses,
        suggested_checks=tuple(json.loads(row["suggested_checks_json"] or "[]")),
        stated_limitations=tuple(json.loads(row["stated_limitations_json"] or "[]")),
        dropped_invalid_citations_count=row["dropped_invalid_citations_count"],
        reason_code=reason_code,
    )


def count_reports(connection: sqlite3.Connection) -> int:
    """Return total persisted investigation count."""
    return int(connection.execute("SELECT count(*) FROM investigations").fetchone()[0])


def list_reports(
    connection: sqlite3.Connection,
    *,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, object]]:
    """Return summaries required by the CLI list command and paginated HTTP API."""
    query = """SELECT i.investigation_id, i.created_at, i.investigation_status,
                  i.diagnosis_status, i.verification_status,
                  (SELECT d.category FROM diagnoses d
                   WHERE d.investigation_id = i.investigation_id
                     AND d.category <> 'unknown'
                   ORDER BY d.rank LIMIT 1) AS primary_diagnosis,
                  l.log_format
           FROM investigations i
           LEFT JOIN log_inputs l ON l.investigation_id = i.investigation_id
           ORDER BY i.created_at DESC, i.investigation_id"""
    params: tuple[int, ...] = ()
    if limit is not None:
        query += " LIMIT ? OFFSET ?"
        params = (limit, offset)
    rows = connection.execute(query, params).fetchall()
    return [
        {
            "investigation_id": row["investigation_id"],
            "created_at": row["created_at"],
            "investigation_status": row["investigation_status"],
            "diagnosis_status": row["diagnosis_status"],
            "verification_status": row["verification_status"],
            "primary_diagnosis": row["primary_diagnosis"],
            "log_format": row["log_format"],
        }
        for row in rows
    ]


def delete_report(connection: sqlite3.Connection, investigation_id: str) -> bool:
    """Delete exactly one investigation and cascade all associated rows."""
    cursor = connection.execute(
        "DELETE FROM investigations WHERE investigation_id = ?", (investigation_id,)
    )
    return cursor.rowcount == 1

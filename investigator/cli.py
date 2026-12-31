"""CLI entry point for investigation and local report retrieval."""

import argparse
import json
import sqlite3
import sys
from typing import BinaryIO, Sequence, TextIO

from investigator.ingestion import DEFAULT_MAX_LOG_BYTES, load_log
from investigator.input_model import InvestigationInputV1, RunMetadataV1
from investigator.persistence.store import (
    StorageError,
    delete_report,
    initialize,
    list_reports,
    load_report,
    save_report,
    save_verification_run_v2,
)
from investigator.reasoning import (
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    MAX_OLLAMA_TIMEOUT_SECONDS,
    MIN_OLLAMA_TIMEOUT_SECONDS,
)
from investigator.redaction import redact_secrets
from investigator.report_model import (
    InvestigationReportV3,
    InvestigationReportV4,
    InvestigationReportV5,
    InvestigationReportV6,
)
from investigator.report_serializer import serialize_report
from investigator.repository import DEFAULT_GIT_LOOKBACK, MAX_GIT_LOOKBACK
from investigator.service import build_report
from investigator.validation import InputValidationError
from investigator.verification.approval import request_approval
from investigator.verification.models import VerificationPlanV1
from investigator.verification.paths import validate_target
from investigator.verification.profiles import get_profile
from investigator.verification.runner import run_verification
from investigator.verification.runtime import find_runtime

_COMMANDS = {"investigate", "list", "show", "delete", "verify"}


def _summary(
    report: (
        InvestigationReportV3
        | InvestigationReportV4
        | InvestigationReportV5
        | InvestigationReportV6
    ),
) -> str:
    source = report.input.log.source_path or "stdin"
    context_status = getattr(report.repository_context, "status", "not_provided")
    context_status = getattr(context_status, "value", context_status)
    diagnosis_lines = [
        f"  Diagnosis: {item.category.value} ({item.rule_id})"
        for item in report.diagnoses
    ]
    if report.unknown_outcome is not None:
        diagnosis_lines.append("  Diagnosis: unknown")
    if not diagnosis_lines:
        diagnosis_lines.append("  Diagnosis: not available")
    lines = [
        "Input accepted.",
        f"Investigation ID: {report.investigation.investigation_id}",
        f"Log source: {source}",
        f"Log format: {report.input.log.format}",
        f"Repository context: {context_status}",
        f"Repository correlations: {len(report.correlations)}",
        f"Verification: {report.lifecycle.verification_status}",
        "Deterministic Findings:",
        *diagnosis_lines,
    ]
    reasoning = getattr(report, "local_model_reasoning", None)
    if reasoning is not None:
        status_text = reasoning.status.value
        reason_suffix = (
            f" ({reasoning.reason_code.value})"
            if reasoning.reason_code is not None
            else ""
        )
        lines.append(f"Local Model Reasoning: {status_text}{reason_suffix}")
        if reasoning.dropped_invalid_citations_count:
            dropped = reasoning.dropped_invalid_citations_count
            lines.append(f"  Dropped invalid citations: {dropped}")
        if reasoning.hypotheses:
            lines.append("Local Model Hypotheses (unverified):")
            for hyp in reasoning.hypotheses:
                refs = ", ".join(hyp.evidence_ids)
                lines.append(f"  - {hyp.claim} [evidence: {refs}]")
    return "\n".join(lines)


def _error_json(code: str, message: str) -> dict[str, object]:
    return {
        "schema_version": 3,
        "errors": [{"code": code, "message": message}],
    }


def _add_input_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--log-file", help="log path; read stdin when omitted")
    parser.add_argument("--repo-path", help="optional local Git repository path")
    parser.add_argument("--job", help="optional job metadata")
    parser.add_argument("--step", help="optional step metadata")
    parser.add_argument("--commit", help="optional commit metadata")
    parser.add_argument(
        "--max-log-bytes",
        type=int,
        default=DEFAULT_MAX_LOG_BYTES,
        help=f"maximum raw log bytes (default: {DEFAULT_MAX_LOG_BYTES})",
    )
    parser.add_argument(
        "--context-lines",
        type=int,
        default=2,
        help="number of surrounding lines in evidence excerpts (default: 2)",
    )
    parser.add_argument(
        "--git-lookback",
        type=int,
        default=DEFAULT_GIT_LOOKBACK,
        help=(
            f"maximum commits to inspect (1-{MAX_GIT_LOOKBACK}; "
            f"default: {DEFAULT_GIT_LOOKBACK})"
        ),
    )
    parser.add_argument(
        "--enable-local-model",
        action="store_true",
        help="enable optional loopback-only Ollama reasoning (disabled by default)",
    )
    parser.add_argument(
        "--ollama-url",
        help="optional loopback Ollama base URL (default: http://127.0.0.1:11434)",
    )
    parser.add_argument(
        "--ollama-model",
        help="optional Ollama model name (no model is hardcoded)",
    )
    parser.add_argument(
        "--ollama-timeout",
        type=int,
        default=DEFAULT_OLLAMA_TIMEOUT_SECONDS,
        help=(
            f"Ollama request timeout in seconds ({MIN_OLLAMA_TIMEOUT_SECONDS}-"
            f"{MAX_OLLAMA_TIMEOUT_SECONDS}; default: {DEFAULT_OLLAMA_TIMEOUT_SECONDS})"
        ),
    )


def _build_report(
    value: InvestigationInputV1,
    context_lines: int,
    git_lookback: int = DEFAULT_GIT_LOOKBACK,
    *,
    enable_local_model: bool = False,
    ollama_url: str | None = None,
    ollama_model: str | None = None,
    ollama_timeout: int = DEFAULT_OLLAMA_TIMEOUT_SECONDS,
) -> InvestigationReportV6:
    return build_report(
        value,
        context_lines=context_lines,
        git_lookback=git_lookback,
        enable_local_model=enable_local_model,
        ollama_url=ollama_url,
        ollama_model=ollama_model,
        ollama_timeout=ollama_timeout,
    )


def _legacy_argv(argv: Sequence[str] | None) -> list[str]:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments or arguments[0] not in _COMMANDS:
        arguments.insert(0, "investigate")
    return arguments


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="investigator")
    commands = parser.add_subparsers(dest="command", required=True)
    investigate = commands.add_parser("investigate", help="analyze a log")
    _add_input_arguments(investigate)
    investigate.add_argument("--db-path", help="SQLite database path")
    investigate.add_argument(
        "--no-persist", action="store_true", help="do not create or write a database"
    )
    list_command = commands.add_parser("list", help="list saved investigations")
    list_command.add_argument("--db-path", help="SQLite database path")
    show = commands.add_parser("show", help="show a saved investigation")
    show.add_argument("investigation_id")
    show.add_argument("--db-path", help="SQLite database path")
    delete = commands.add_parser("delete", help="delete one saved investigation")
    delete.add_argument("investigation_id")
    delete.add_argument("--db-path", help="SQLite database path")
    verify = commands.add_parser("verify", help="run an approved allowlisted check")
    verify.add_argument("investigation_id")
    verify.add_argument("--check-id", choices=("pytest", "ruff"), required=True)
    verify.add_argument("--target")
    verify.add_argument("--repo-path")
    verify.add_argument("--image")
    verify.add_argument("--timeout", type=int, default=60)
    verify.add_argument("--allow-host-execution", action="store_true")
    verify.add_argument("--approve-execution", action="store_true")
    verify.add_argument("--db-path")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    stdin: BinaryIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run the selected CLI operation and return its exit status."""
    output = stdout if stdout is not None else sys.stdout
    errors = stderr if stderr is not None else sys.stderr
    parser = _parser()
    args = parser.parse_args(_legacy_argv(argv))

    if args.command == "investigate":
        if args.context_lines < 0:
            parser.error("--context-lines must be non-negative")
        if not 1 <= args.git_lookback <= MAX_GIT_LOOKBACK:
            parser.error(f"--git-lookback must be between 1 and {MAX_GIT_LOOKBACK}")
        if (
            not MIN_OLLAMA_TIMEOUT_SECONDS
            <= args.ollama_timeout
            <= MAX_OLLAMA_TIMEOUT_SECONDS
        ):
            parser.error(
                f"--ollama-timeout must be between {MIN_OLLAMA_TIMEOUT_SECONDS} "
                f"and {MAX_OLLAMA_TIMEOUT_SECONDS}"
            )
        try:
            log = load_log(args.log_file, args.max_log_bytes, stdin)
            input_value = InvestigationInputV1(
                log=log,
                repository_path=args.repo_path,
                metadata=RunMetadataV1(
                    job=args.job, step=args.step, commit=args.commit
                ),
            )
        except InputValidationError as error:
            output.write(
                json.dumps(
                    {"schema_version": 1, "errors": [error.error.to_dict()]},
                    ensure_ascii=False,
                )
                + "\n"
            )
            errors.write(f"Input validation failed: {error.error.message}\n")
            return 2
        report = _build_report(
            input_value,
            args.context_lines,
            args.git_lookback,
            enable_local_model=args.enable_local_model,
            ollama_url=args.ollama_url,
            ollama_model=args.ollama_model,
            ollama_timeout=args.ollama_timeout,
        )
        try:
            if not args.no_persist:
                connection = initialize(args.db_path)
                try:
                    save_report(connection, report)
                finally:
                    connection.close()
        except (StorageError, sqlite3.Error):
            output.write(
                json.dumps(
                    _error_json("storage_error", "Could not save investigation.")
                )
                + "\n"
            )
            errors.write("Investigation persistence failed.\n")
            return 3
        output.write(json.dumps(serialize_report(report), ensure_ascii=False) + "\n")
        errors.write(_summary(report) + "\n")
        return 0

    if args.command == "verify":
        if not 1 <= args.timeout <= 300:
            parser.error("--timeout must be between 1 and 300")
        try:
            connection = initialize(args.db_path)
            try:
                report = load_report(connection, args.investigation_id)
                if report is None:
                    output.write(
                        json.dumps(
                            _error_json(
                                "investigation_not_found", "Investigation not found."
                            )
                        )
                        + "\n"
                    )
                    return 3
                saved_repo = report.input.repository_path
                workspace_arg = args.repo_path or saved_repo
                if not workspace_arg:
                    output.write(
                        json.dumps(
                            _error_json(
                                "repository_path_missing",
                                "A local repository path is required.",
                            )
                        )
                        + "\n"
                    )
                    return 3
                profile = get_profile(args.check_id)
                workspace, target = validate_target(
                    workspace_arg, args.target or profile.target_default
                )
                host_mode = args.allow_host_execution
                executable = sys.executable if host_mode else "python"
                plan = VerificationPlanV1(
                    investigation_id=args.investigation_id,
                    check_id=args.check_id,
                    workspace_path=str(workspace),
                    target_path=target,
                    preflight_argv=profile.preflight_argv(executable),
                    argv=profile.argv(target, executable),
                    isolation_mode="host_opt_in" if host_mode else "container",
                    runtime_name=find_runtime(),
                    image_ref=args.image,
                    timeout_seconds=args.timeout,
                )
                errors.write(
                    redact_secrets(
                        "Verification plan: "
                        f"{plan.check_id}; argv={plan.argv!r}; "
                        f"workspace={plan.workspace_path}; target={plan.target_path}; "
                        f"mode={plan.isolation_mode}; network=none; read_only=true; "
                        f"memory={plan.memory_bytes}; cpus={plan.cpus}; "
                        f"timeout={plan.timeout_seconds}s; output_cap="
                        f"{plan.output_limit_bytes_per_stream} bytes/stream\n"
                    ).text
                )
                interactive = bool(getattr(sys.stdin, "isatty", lambda: False)())
                approval_source = request_approval(
                    interactive=interactive,
                    approved_flag=args.approve_execution,
                )
                if approval_source is None:
                    output.write(
                        json.dumps(
                            {
                                "schema_version": 5,
                                "investigation_id": args.investigation_id,
                                "verification_status": "not_run",
                                "verification_runs": [],
                            }
                        )
                        + "\n"
                    )
                    errors.write("Verification not run; approval was not granted.\n")
                    return 0
                run = run_verification(
                    plan,
                    approval_source=approval_source,
                    allow_host_execution=args.allow_host_execution,
                )
                save_verification_run_v2(connection, run)
                updated = load_report(connection, args.investigation_id)
                output.write(
                    json.dumps(serialize_report(updated), ensure_ascii=False) + "\n"
                )
                errors.write(f"Verification: {run.status} ({run.reason_code})\n")
                return 0
            finally:
                connection.close()
        except (StorageError, sqlite3.Error):
            output.write(
                json.dumps(
                    _error_json("storage_error", "Could not access the database.")
                )
                + "\n"
            )
            return 3
        except ValueError as error:
            output.write(
                json.dumps(_error_json("invalid_verification_target", str(error)))
                + "\n"
            )
            return 2

    try:
        connection = initialize(args.db_path)
        try:
            if args.command == "list":
                reports = list_reports(connection)
                output.write(json.dumps(reports, ensure_ascii=False) + "\n")
                errors.write(f"Saved investigations: {len(reports)}\n")
                return 0
            if args.command == "show":
                report = load_report(connection, args.investigation_id)
                if report is None:
                    output.write(
                        json.dumps(
                            _error_json(
                                "investigation_not_found", "Investigation not found."
                            )
                        )
                        + "\n"
                    )
                    errors.write("Investigation not found.\n")
                    return 3
                output.write(
                    json.dumps(serialize_report(report), ensure_ascii=False) + "\n"
                )
                errors.write(_summary(report) + "\n")
                return 0
            deleted = delete_report(connection, args.investigation_id)
            if not deleted:
                output.write(
                    json.dumps(
                        _error_json(
                            "investigation_not_found", "Investigation not found."
                        )
                    )
                    + "\n"
                )
                errors.write("Investigation not found.\n")
                return 3
            output.write(
                json.dumps({"deleted": args.investigation_id}, ensure_ascii=False)
                + "\n"
            )
            errors.write(f"Deleted investigation {args.investigation_id}.\n")
            return 0
        finally:
            connection.close()
    except (StorageError, sqlite3.Error):
        output.write(
            json.dumps(_error_json("storage_error", "Could not access the database."))
            + "\n"
        )
        errors.write("Investigation storage failed.\n")
        return 3

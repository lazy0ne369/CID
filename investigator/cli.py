"""CLI entry point for validating and normalizing investigation input."""

import argparse
import json
import sys
from typing import BinaryIO, Sequence, TextIO

from investigator.diagnosis import diagnose
from investigator.evidence import collect_evidence
from investigator.ingestion import DEFAULT_MAX_LOG_BYTES, load_log
from investigator.input_model import InvestigationInputV1, RunMetadataV1
from investigator.normalization import normalize_log
from investigator.parsing import extract_findings, parse_steps
from investigator.validation import InputValidationError


def _summary(value: InvestigationInputV1, diagnosis_lines: list[str]) -> str:
    log = value.log
    source = log.source_path if log.source_path is not None else "stdin"
    repository = value.repository_path or "not supplied"
    metadata = value.metadata
    return "\n".join(
        [
            "Input accepted.",
            f"Log source: {source}",
            f"Log format: {log.format}",
            f"Repository context: {repository}",
            f"Job: {metadata.job or 'not supplied'}",
            f"Step: {metadata.step or 'not supplied'}",
            f"Commit: {metadata.commit or 'not supplied'}",
            f"Redactions: {len(log.redactions)}",
            *diagnosis_lines,
        ]
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    stdin: BinaryIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Read and validate CLI input, returning 0 or a validation exit code."""
    output = stdout if stdout is not None else sys.stdout
    errors = stderr if stderr is not None else sys.stderr
    parser = argparse.ArgumentParser(prog="investigator")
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
    args = parser.parse_args(argv)
    if args.context_lines < 0:
        parser.error("--context-lines must be non-negative")

    try:
        log = load_log(args.log_file, args.max_log_bytes, stdin)
        value = InvestigationInputV1(
            log=log,
            repository_path=args.repo_path,
            metadata=RunMetadataV1(
                job=args.job,
                step=args.step,
                commit=args.commit,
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

    normalized = normalize_log(value)
    steps = parse_steps(normalized)
    findings = extract_findings(normalized, steps)
    evidence = collect_evidence(normalized, findings, steps, args.context_lines)
    diagnosis_report = diagnose(findings, evidence)
    report = {
        "schema_version": 1,
        "input": value.to_dict(),
        "normalized_log": normalized.to_dict(),
        "steps": [step.to_dict() for step in steps],
        "findings": [finding.to_dict() for finding in findings],
        "evidence": [item.to_dict() for item in evidence],
        **diagnosis_report.to_dict(),
    }
    output.write(json.dumps(report, ensure_ascii=False) + "\n")
    if diagnosis_report.diagnoses:
        diagnosis_lines = [
            f"Diagnosis: {item.category.value} ({item.rule_id})"
            for item in diagnosis_report.diagnoses
        ]
    else:
        diagnosis_lines = ["Diagnosis: unknown"]
    errors.write(_summary(value, diagnosis_lines) + "\n")
    return 0

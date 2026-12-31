"""Shared investigation report builder reused by CLI and optional HTTP API."""

from datetime import datetime, timezone
from uuid import uuid4

from investigator.correlation import correlate
from investigator.diagnosis import diagnose
from investigator.evidence import collect_evidence
from investigator.input_model import InvestigationInputV1
from investigator.normalization import normalize_log
from investigator.parsing import extract_findings, parse_steps
from investigator.reasoning import (
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    run_local_model_reasoning,
)
from investigator.report_model import (
    DiagnosisV2,
    InvestigationReportV3,
    InvestigationReportV4,
    InvestigationReportV5,
    InvestigationReportV6,
    InvestigationV1,
    LifecycleStatusV1,
    RecommendationV1,
    UnknownOutcomeV2,
)
from investigator.repository import DEFAULT_GIT_LOOKBACK, collect_repository_context


def build_report(
    value: InvestigationInputV1,
    context_lines: int = 2,
    git_lookback: int = DEFAULT_GIT_LOOKBACK,
    *,
    enable_local_model: bool = False,
    ollama_url: str | None = None,
    ollama_model: str | None = None,
    ollama_timeout: int = DEFAULT_OLLAMA_TIMEOUT_SECONDS,
) -> InvestigationReportV6:
    """Run the complete deterministic investigation pipeline and optional model."""
    normalized = normalize_log(value)
    steps = parse_steps(normalized)
    findings = extract_findings(normalized, steps)
    evidence = collect_evidence(normalized, findings, steps, context_lines)
    result = diagnose(findings, evidence)
    now = datetime.now(timezone.utc).isoformat()
    investigation_id = str(uuid4())
    diagnoses = tuple(
        DiagnosisV2.from_v1(item, rank)
        for rank, item in enumerate(result.diagnoses, start=1)
    )
    recommendations = tuple(
        RecommendationV1(
            recommendation_id=f"recommendation-{rank}",
            diagnosis_id=f"diagnosis-{rank}",
            ordinal=rank - 1,
            action=item.recommended_next_action,
        )
        for rank, item in enumerate(result.diagnoses, start=1)
    )
    unknown_outcome = None
    if result.unknown_outcome is not None:
        unknown_outcome = UnknownOutcomeV2.from_v1(result.unknown_outcome)
        recommendations += (
            RecommendationV1(
                recommendation_id="recommendation-unknown",
                diagnosis_id=None,
                ordinal=len(recommendations),
                action=result.unknown_outcome.recommended_next_action,
            ),
        )
    diagnosis_status = (
        "diagnosed"
        if diagnoses
        else "insufficient_evidence"
        if unknown_outcome is not None
        else "unknown"
    )
    context = collect_repository_context(
        value.repository_path, value.metadata.commit, git_lookback
    )
    correlations = correlate(tuple(findings), tuple(evidence), context)
    base = InvestigationReportV3(
        investigation=InvestigationV1(investigation_id, now, now),
        input=value,
        normalized_log=normalized,
        steps=tuple(steps),
        findings=tuple(findings),
        evidence=tuple(evidence),
        repository_context=None,
        correlations=(),
        diagnoses=diagnoses,
        unknown_outcome=unknown_outcome,
        recommendations=recommendations,
        lifecycle=LifecycleStatusV1(
            investigation_status="completed",
            diagnosis_status=diagnosis_status,
            verification_status="not_run",
        ),
        verification_runs=(),
    )
    report_v5 = InvestigationReportV5(
        base=InvestigationReportV4(base=base, verification_runs_v2=()),
        repository_context=context,
        correlations=correlations,
    )
    reasoning = run_local_model_reasoning(
        enabled=enable_local_model,
        findings=tuple(findings),
        evidence=tuple(evidence),
        diagnoses=diagnoses,
        unknown_outcome=unknown_outcome,
        correlations=correlations,
        ollama_url=ollama_url,
        ollama_model=ollama_model,
        timeout_seconds=ollama_timeout,
    )
    return InvestigationReportV6(base=report_v5, local_model_reasoning=reasoning)

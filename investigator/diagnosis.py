"""Specificity-ranked deterministic diagnosis rules."""

from investigator.result_model import (
    DiagnosisReportV1,
    DiagnosisResultV1,
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FailureCategory,
    FindingKind,
    SpecificityTier,
    UnknownOutcomeV1,
)

_RULES = (
    (
        "INV-PIP-INSTALL-001",
        FailureCategory.DEPENDENCY_INSTALL_FAILURE,
        SpecificityTier.ROOT_CAUSE,
        EvidenceStrength.HIGH,
        (FindingKind.INSTALL_FAILURE,),
        "The log contains a package installation, resolution, build, or "
        "registry failure.",
        "Check dependency constraints, package build requirements, and "
        "registry availability.",
    ),
    (
        "INV-MISSING-DEPENDENCY-001",
        FailureCategory.MISSING_DEPENDENCY,
        SpecificityTier.ROOT_CAUSE,
        EvidenceStrength.HIGH,
        (FindingKind.DEPENDENCY,),
        "The Python process could not import a named module.",
        "Check the dependency declaration and the failing job's install step.",
    ),
    (
        "INV-PYTHON-RUNTIME-001",
        FailureCategory.SYNTAX_OR_RUNTIME_ERROR,
        SpecificityTier.ROOT_CAUSE,
        EvidenceStrength.HIGH,
        (FindingKind.PYTHON_ERROR,),
        "The log contains a Python syntax, indentation, or traceback signal.",
        "Inspect the cited traceback location and reproduce the failing check.",
    ),
    (
        "INV-PYTEST-FAILURE-001",
        FailureCategory.TEST_FAILURE,
        SpecificityTier.TEST_SYMPTOM,
        EvidenceStrength.HIGH,
        (FindingKind.PYTEST_FAILURE, FindingKind.PYTEST_SUMMARY, FindingKind.ASSERTION),
        "The log contains a pytest failure, summary, collection error, or assertion.",
        "Inspect the failed test and its nearby sanitized evidence.",
    ),
    (
        "INV-COMMAND-EXIT-001",
        FailureCategory.COMMAND_EXIT_FAILURE,
        SpecificityTier.EXIT_SYMPTOM,
        EvidenceStrength.LOW,
        (FindingKind.COMMAND_EXIT,),
        "The process reported a non-zero exit code without a more specific diagnosis.",
        "Inspect the preceding step output; do not execute the logged command.",
    ),
)


def diagnose(
    findings: tuple[ExtractedFindingV1, ...], evidence: tuple[EvidenceItemV1, ...]
) -> DiagnosisReportV1:
    """Return all matched diagnoses in deterministic specificity order."""
    diagnoses: list[DiagnosisResultV1] = []
    for rule_id, category, tier, strength, kinds, rationale, action in _RULES:
        matching = [finding for finding in findings if finding.kind in kinds]
        if not matching:
            continue
        if category is FailureCategory.DEPENDENCY_INSTALL_FAILURE and all(
            "network" in item.message.lower() or "http" in item.message.lower()
            for item in matching
        ):
            strength = EvidenceStrength.MEDIUM
        matched_ids = {finding.finding_id for finding in matching}
        evidence_ids = tuple(
            item.evidence_id
            for item in evidence
            if matched_ids.intersection(item.finding_ids)
        )
        diagnoses.append(
            DiagnosisResultV1(
                rule_id, category, tier, strength, rationale, evidence_ids, action
            )
        )
    if diagnoses:
        return DiagnosisReportV1(tuple(diagnoses), None)
    unknown = UnknownOutcomeV1(
        rule_id="INV-UNKNOWN-001",
        category=FailureCategory.UNKNOWN,
        rationale="The available log contains no supported failure signal.",
        evidence_ids=tuple(item.evidence_id for item in evidence),
        evidence_strength=EvidenceStrength.LOW,
        recommended_next_action=(
            "Request the complete failing-step log and relevant job metadata."
        ),
    )
    return DiagnosisReportV1((), unknown)

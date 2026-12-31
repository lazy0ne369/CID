"""Deterministic repository-to-failure hypothesis correlations."""

import re

from investigator.repository_model import (
    CorrelationResultV1,
    RepositoryContextStatus,
    RepositoryContextV1,
)
from investigator.result_model import (
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FindingKind,
)

_MANIFEST_NAMES = (
    "requirements*.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "pipfile*",
    "poetry.lock",
    "uv.lock",
)
_FILE_PATH = re.compile(r"(?:File \"([^\"]+)\"|([\w./\\-]+\.py):\d+)")


def _normalize_path(value: str) -> str:
    return value.replace("\\", "/").removeprefix("./").lstrip("/")


def _repository_relative_path(value: str, repository_path: str | None) -> str:
    normalized = _normalize_path(value)
    if repository_path is None:
        return normalized
    root = _normalize_path(repository_path).rstrip("/")
    prefix = f"{root}/"
    if normalized.casefold().startswith(prefix.casefold()):
        return normalized[len(prefix) :]
    return normalized


def _finding_path(finding: ExtractedFindingV1) -> str | None:
    if finding.test_id and "::" in finding.test_id:
        candidate = finding.test_id.split("::", 1)[0]
        if "." in candidate or "/" in candidate or "\\" in candidate:
            return _normalize_path(candidate)
    match = _FILE_PATH.search(finding.message)
    if match:
        return _normalize_path(match.group(1) or match.group(2))
    return None


def _is_manifest(path: str) -> bool:
    from fnmatch import fnmatch

    name = _normalize_path(path).rsplit("/", 1)[-1].lower()
    return any(fnmatch(name, pattern) for pattern in _MANIFEST_NAMES)


def _append(
    output: list[CorrelationResultV1],
    finding: ExtractedFindingV1,
    evidence_ids: tuple[str, ...],
    *,
    rule_id: str,
    basis: str,
    commit_sha: str | None,
    file_path: str | None,
    strength: EvidenceStrength,
    hypothesis: str,
) -> None:
    output.append(
        CorrelationResultV1(
            correlation_id=f"C{len(output) + 1:04d}",
            rule_id=rule_id,
            relationship="hypothesis",
            basis=basis,
            evidence_ids=evidence_ids,
            commit_sha=commit_sha,
            file_path=file_path,
            strength=strength,
            hypothesis=hypothesis,
        )
    )


def correlate(
    findings: tuple[ExtractedFindingV1, ...] | list[ExtractedFindingV1],
    evidence: tuple[EvidenceItemV1, ...] | list[EvidenceItemV1],
    repository_context: RepositoryContextV1,
) -> tuple[CorrelationResultV1, ...]:
    """Return stable hypotheses linked only to evidence for each finding."""
    if (
        repository_context.status
        not in (
            RepositoryContextStatus.AVAILABLE,
            RepositoryContextStatus.PARTIAL,
        )
        or not repository_context.commits
    ):
        return ()

    evidence_by_finding: dict[str, tuple[str, ...]] = {}
    for finding in findings:
        evidence_by_finding[finding.finding_id] = tuple(
            item.evidence_id
            for item in evidence
            if finding.finding_id in item.finding_ids
        )

    results: list[CorrelationResultV1] = []
    for finding in findings:
        linked_ids = evidence_by_finding[finding.finding_id]
        if not linked_ids:
            continue
        changed = [
            (commit, file)
            for commit in repository_context.commits
            for file in commit.changed_files
        ]
        direct_match = False

        if finding.kind in (FindingKind.DEPENDENCY, FindingKind.INSTALL_FAILURE):
            match = next(
                ((commit, file) for commit, file in changed if _is_manifest(file.path)),
                None,
            )
            if match:
                direct_match = True
                commit, file = match
                _append(
                    results,
                    finding,
                    linked_ids,
                    rule_id="dep_manifest_change",
                    basis=f"Changed dependency/build manifest: {file.path}",
                    commit_sha=commit.commit_sha,
                    file_path=file.path,
                    strength=EvidenceStrength.HIGH,
                    hypothesis=(
                        "A dependency/build manifest changed in inspected history "
                        "and may relate to this dependency finding."
                    ),
                )

        candidate_path = _finding_path(finding)
        if candidate_path:
            candidate_path = _repository_relative_path(
                candidate_path, repository_context.repo_path
            )
        if candidate_path:
            match = next(
                (
                    (commit, file, endpoint)
                    for commit, file in changed
                    for endpoint in (file.path, file.previous_path)
                    if endpoint and _normalize_path(endpoint) == candidate_path
                ),
                None,
            )
            if match:
                direct_match = True
                commit, file, _endpoint = match
                _append(
                    results,
                    finding,
                    linked_ids,
                    rule_id="failing_file_change",
                    basis=f"Changed file overlaps failure path: {candidate_path}",
                    commit_sha=commit.commit_sha,
                    file_path=file.path,
                    strength=EvidenceStrength.HIGH,
                    hypothesis=(
                        "The cited failing file changed in inspected history "
                        "and may relate to this finding."
                    ),
                )

        workflow_match = next(
            (
                (commit, file)
                for commit, file in changed
                if _normalize_path(file.path).startswith(".github/workflows/")
            ),
            None,
        )
        if workflow_match and (
            finding.step_path is not None or finding.kind == FindingKind.COMMAND_EXIT
        ):
            direct_match = True
            commit, file = workflow_match
            _append(
                results,
                finding,
                linked_ids,
                rule_id="workflow_config_change",
                basis=f"Workflow file changed: {file.path}",
                commit_sha=commit.commit_sha,
                file_path=file.path,
                strength=EvidenceStrength.LOW,
                hypothesis=(
                    "A workflow configuration changed recently; this is temporal "
                    "context only."
                ),
            )

        if not direct_match:
            latest = repository_context.commits[0]
            _append(
                results,
                finding,
                linked_ids,
                rule_id="recent_commit_context",
                basis=(
                    "Repository history was inspected; no direct changed-file "
                    "match was found."
                ),
                commit_sha=latest.commit_sha,
                file_path=None,
                strength=EvidenceStrength.LOW,
                hypothesis=(
                    "Repository history was inspected; no direct changed-file match "
                    "was found."
                ),
            )
    return tuple(results)

from investigator.correlation import correlate
from investigator.repository_model import (
    ChangedFileStatus,
    ChangedFileV1,
    CommitSummaryV1,
    RepositoryContextStatus,
    RepositoryContextV1,
)
from investigator.result_model import (
    EvidenceItemV1,
    EvidenceStrength,
    ExtractedFindingV1,
    FindingKind,
)


def context(*files: ChangedFileV1) -> RepositoryContextV1:
    return RepositoryContextV1(
        status=RepositoryContextStatus.AVAILABLE,
        commits=(
            CommitSummaryV1(
                "a" * 40,
                "a" * 7,
                "2026-12-30T00:00:00+00:00",
                "synthetic commit",
                tuple(files),
            ),
        ),
        workflow_files=(".github/workflows/ci.yml",),
    )


def finding(kind: FindingKind, message: str = "failure", test_id=None):
    return ExtractedFindingV1("f1", kind, message, 4, ("Tests",), test_id=test_id)


def evidence(item: ExtractedFindingV1):
    return (
        EvidenceItemV1("e1", 4, 4, item.step_path, item.message, (item.finding_id,)),
    )


def test_dependency_manifest_change_is_a_high_strength_hypothesis():
    item = finding(FindingKind.DEPENDENCY, "No module named sample")
    result = correlate(
        (item,),
        evidence(item),
        context(ChangedFileV1(ChangedFileStatus.MODIFIED, "pyproject.toml")),
    )

    assert len(result) == 1
    assert result[0].rule_id == "dep_manifest_change"
    assert result[0].strength == EvidenceStrength.HIGH
    assert result[0].relationship == "hypothesis"
    assert result[0].evidence_ids == ("e1",)


def test_renamed_failing_file_matches_previous_path():
    item = finding(
        FindingKind.PYTHON_ERROR,
        "Traceback in src/current.py:9",
        "src/old.py::test_bad",
    )
    result = correlate(
        (item,),
        evidence(item),
        context(
            ChangedFileV1(ChangedFileStatus.RENAMED, "src/current.py", "src/old.py")
        ),
    )

    assert result[0].rule_id == "failing_file_change"
    assert result[0].file_path == "src/current.py"


def test_absolute_windows_traceback_path_is_made_repository_relative():
    item = finding(FindingKind.PYTHON_ERROR, r'File "C:\repo\tests\test_fail.py":12')
    repository = RepositoryContextV1(
        status=RepositoryContextStatus.AVAILABLE,
        repo_path=r"C:\repo",
        commits=(
            CommitSummaryV1(
                "a" * 40,
                "a" * 7,
                "2026-12-30T00:00:00+00:00",
                "synthetic commit",
                (ChangedFileV1(ChangedFileStatus.MODIFIED, "tests/test_fail.py"),),
            ),
        ),
    )

    result = correlate((item,), evidence(item), repository)

    assert result[0].rule_id == "failing_file_change"


def test_workflow_change_is_weak_temporal_context():
    item = finding(FindingKind.COMMAND_EXIT, "Process exited 1")
    result = correlate(
        (item,),
        evidence(item),
        context(ChangedFileV1(ChangedFileStatus.MODIFIED, ".github/workflows/ci.yml")),
    )

    assert result[0].rule_id == "workflow_config_change"
    assert result[0].strength == EvidenceStrength.LOW
    assert "temporal" in result[0].hypothesis


def test_no_direct_overlap_emits_weak_recent_context():
    item = finding(FindingKind.ASSERTION, "assertion failed")
    result = correlate(
        (item,),
        evidence(item),
        context(ChangedFileV1(ChangedFileStatus.MODIFIED, "README.md")),
    )

    assert result[0].rule_id == "recent_commit_context"
    assert result[0].strength == EvidenceStrength.LOW


def test_unavailable_context_emits_no_correlations():
    item = finding(FindingKind.DEPENDENCY)
    missing = RepositoryContextV1(status=RepositoryContextStatus.UNAVAILABLE)
    assert correlate((item,), evidence(item), missing) == ()

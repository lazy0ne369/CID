import subprocess
from datetime import datetime

from investigator.repository import collect_repository_context
from investigator.repository_model import RepositoryContextStatus, RepositoryReasonCode
from tests.helpers.git_repo_factory import commit_all, init_repository, write_file


def test_missing_path_and_non_git_directory_return_structured_context(tmp_path):
    missing = collect_repository_context(str(tmp_path / "missing"))
    plain = tmp_path / "plain"
    plain.mkdir()
    not_git = collect_repository_context(str(plain))

    assert missing.status == RepositoryContextStatus.UNAVAILABLE
    assert missing.reason_code == RepositoryReasonCode.PATH_NOT_FOUND
    assert not_git.reason_code == RepositoryReasonCode.NOT_GIT_WORKTREE


def test_nested_directory_is_not_accepted_as_parent_repository(tmp_path):
    outer = init_repository(tmp_path / "outer")
    nested = outer / "nested"
    nested.mkdir()

    context = collect_repository_context(str(nested))

    assert context.reason_code == RepositoryReasonCode.NOT_GIT_WORKTREE


def test_collects_commit_metadata_workflows_and_redacts_subject(tmp_path):
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "pyproject.toml", "[project]\nname='sample'\n")
    write_file(repo, ".github/workflows/ci.yml", "name: CI\n")
    write_file(repo, ".github/workflows/local-only.yml", "name: local\n")
    subject = "dependency update TOKEN=synthetic-git-secret-123"
    commit = commit_all(repo, subject)
    before = subprocess.run(
        ("git", "status", "--porcelain"),
        cwd=repo,
        shell=False,
        capture_output=True,
        check=True,
    ).stdout

    context = collect_repository_context(str(repo))

    after = subprocess.run(
        ("git", "status", "--porcelain"),
        cwd=repo,
        shell=False,
        capture_output=True,
        check=True,
    ).stdout
    assert context.status == RepositoryContextStatus.AVAILABLE
    assert context.anchor_commit_sha == commit
    assert context.commits[0].commit_sha == commit
    assert (
        datetime.fromisoformat(context.commits[0].author_date).utcoffset() is not None
    )
    assert "synthetic-git-secret-123" not in context.commits[0].subject
    assert context.workflow_files == (
        ".github/workflows/ci.yml",
        ".github/workflows/local-only.yml",
    )
    assert before == after


def test_lookback_is_bounded_and_marks_truncated_history(tmp_path):
    repo = init_repository(tmp_path / "repo")
    for index in range(3):
        write_file(repo, f"file-{index}.txt", str(index))
        commit_all(repo, f"commit {index}")

    context = collect_repository_context(str(repo), lookback=2)

    assert len(context.commits) == 2
    assert context.lookback_limit == 2
    assert context.truncated_history is True


def test_detached_head_is_recorded_without_repo_failure(tmp_path):
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "file.txt", "content")
    sha = commit_all(repo, "initial")
    subprocess.run(
        ("git", "checkout", "--detach", sha), cwd=repo, shell=False, check=True
    )

    context = collect_repository_context(str(repo))

    assert context.status == RepositoryContextStatus.AVAILABLE
    assert context.detached is True
    assert context.branch is None


def test_empty_repository_is_partial(tmp_path):
    repo = init_repository(tmp_path / "repo")
    context = collect_repository_context(str(repo))

    assert context.status == RepositoryContextStatus.PARTIAL
    assert context.reason_code == RepositoryReasonCode.EMPTY_REPOSITORY
    assert context.commits == ()


def test_unresolvable_sha_falls_back_to_head_with_reason(tmp_path):
    repo = init_repository(tmp_path / "repo")
    write_file(repo, "file.txt", "content")
    commit_all(repo, "initial")
    context = collect_repository_context(str(repo), commit_sha="f" * 40)

    assert context.status == RepositoryContextStatus.PARTIAL
    assert context.reason_code == RepositoryReasonCode.COMMIT_NOT_FOUND
    assert context.commits


def test_shallow_clone_marks_shallow_history(tmp_path):
    repo = init_repository(tmp_path / "repo")
    for index in range(2):
        write_file(repo, f"file-{index}.txt", str(index))
        commit_all(repo, f"commit {index}")
    shallow = tmp_path / "shallow"
    subprocess.run(
        (
            "git",
            "-c",
            "protocol.file.allow=always",
            "clone",
            "--quiet",
            "--depth=1",
            "--no-local",
            str(repo),
            str(shallow),
        ),
        shell=False,
        check=True,
    )

    context = collect_repository_context(str(shallow))

    assert context.shallow is True
    assert context.status == RepositoryContextStatus.PARTIAL
    assert RepositoryReasonCode.SHALLOW_HISTORY in context.warning_codes

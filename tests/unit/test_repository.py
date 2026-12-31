import subprocess
from pathlib import Path

import pytest

from investigator.repository import (
    build_git_argv,
    collect_repository_context,
    parse_name_status_z,
    safe_git_env,
    validate_commit_sha,
)
from investigator.repository_model import (
    ChangedFileStatus,
    ChangedFileV1,
    RepositoryContextStatus,
    RepositoryContextV1,
    RepositoryReasonCode,
)


def test_repository_enums_serialize_as_lowercase_values() -> None:
    assert RepositoryContextStatus.PARTIAL.value == "partial"
    assert RepositoryReasonCode.EMPTY_REPOSITORY.value == "empty_repository"
    assert ChangedFileStatus.RENAMED.value == "renamed"


def test_rename_keeps_both_path_endpoints() -> None:
    changed = ChangedFileV1(ChangedFileStatus.RENAMED, "new.py", "old.py")
    assert changed.to_dict() == {
        "status": "renamed",
        "path": "new.py",
        "previous_path": "old.py",
    }


def test_context_statuses_keep_reason_and_history_shape() -> None:
    not_provided = RepositoryContextV1(status=RepositoryContextStatus.NOT_PROVIDED)
    partial = RepositoryContextV1(
        status=RepositoryContextStatus.PARTIAL,
        reason_code=RepositoryReasonCode.EMPTY_REPOSITORY,
        warning_codes=(RepositoryReasonCode.EMPTY_REPOSITORY,),
    )
    unavailable = RepositoryContextV1(
        status=RepositoryContextStatus.UNAVAILABLE,
        reason_code=RepositoryReasonCode.NOT_GIT_WORKTREE,
    )

    assert not_provided.to_dict()["status"] == "not_provided"
    assert partial.to_dict()["warning_codes"] == ["empty_repository"]
    assert unavailable.to_dict()["reason_code"] == "not_git_worktree"


def test_commit_sha_validation_rejects_option_like_or_malformed_values() -> None:
    assert validate_commit_sha("a" * 40) == "a" * 40
    for value in ("--help", "abcdef", "g" * 40, "../HEAD"):
        try:
            validate_commit_sha(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted invalid commit ref: {value}")


def test_name_status_z_parses_renames_and_unusual_paths() -> None:
    raw = (
        b"M\0folder/newline\nname.py\0"
        b"R100\0old file.py\0new-\xe2\x98\x83.py\0"
        b"A\0added.py\0D\0deleted.py\0"
    )

    changed = parse_name_status_z(raw)

    assert [(item.status.value, item.path, item.previous_path) for item in changed] == [
        ("modified", "folder/newline\nname.py", None),
        ("renamed", "new-☃.py", "old file.py"),
        ("added", "added.py", None),
        ("deleted", "deleted.py", None),
    ]


def test_name_status_z_rejects_truncated_records() -> None:
    try:
        parse_name_status_z(b"R100\0old.py\0")
    except ValueError:
        pass
    else:
        raise AssertionError("accepted rename without a destination")


def test_git_argv_disables_external_git_behaviors() -> None:
    argv = build_git_argv(("rev-parse", "--is-inside-work-tree"))
    assert argv[0] == "git"
    assert "--no-pager" in argv
    assert "core.fsmonitor=false" in argv
    assert "diff.external=" in argv
    assert any(item.startswith("core.hooksPath=") for item in argv)


def test_git_environment_removes_inherited_git_overrides(monkeypatch) -> None:
    monkeypatch.setenv("GIT_DIR", "C:/attacker/repo")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    env = safe_git_env()

    assert "GIT_DIR" not in env
    assert "GIT_CONFIG_COUNT" not in env
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_OPTIONAL_LOCKS"] == "0"


def test_collector_passes_fixed_noninteractive_process_options(tmp_path, monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        hook_setting = next(
            item for item in argv if item.startswith("core.hooksPath=")
        )
        hook_directory = Path(hook_setting.removeprefix("core.hooksPath="))
        calls.append(
            (argv, kwargs, hook_directory.is_dir(), tuple(hook_directory.iterdir()))
        )
        return subprocess.CompletedProcess(argv, 1, b"", b"")

    monkeypatch.setattr("investigator.repository.subprocess.run", fake_run)
    context = collect_repository_context(str(tmp_path))

    assert context.reason_code == RepositoryReasonCode.NOT_GIT_WORKTREE
    argv, kwargs, hooks_exist, hook_entries = calls[0]
    assert argv[0] == "git"
    assert kwargs["shell"] is False
    assert kwargs["capture_output"] is True
    assert kwargs["timeout"] == 5
    assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert hooks_exist
    assert hook_entries == ()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (FileNotFoundError, RepositoryReasonCode.GIT_UNAVAILABLE),
        (subprocess.TimeoutExpired, RepositoryReasonCode.GIT_TIMEOUT),
    ],
)
def test_collector_maps_missing_git_and_timeout(
    tmp_path, monkeypatch, failure, expected
):
    def fail(*_args, **_kwargs):
        if failure is subprocess.TimeoutExpired:
            raise failure("git", 5)
        raise failure()

    monkeypatch.setattr("investigator.repository.subprocess.run", fail)
    context = collect_repository_context(str(tmp_path))

    assert context.status == RepositoryContextStatus.UNAVAILABLE
    assert context.reason_code == expected

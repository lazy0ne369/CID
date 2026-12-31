"""Bounded, read-only local Git metadata collection."""

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from investigator.redaction import redact_secrets
from investigator.repository_model import (
    ChangedFileStatus,
    ChangedFileV1,
    CommitSummaryV1,
    RepositoryContextStatus,
    RepositoryContextV1,
    RepositoryReasonCode,
)

DEFAULT_GIT_LOOKBACK = 10
MAX_GIT_LOOKBACK = 100
GIT_TIMEOUT_SECONDS = 5
_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{7,40}$")


def build_git_argv(
    arguments: Sequence[str], hooks_path: str | Path | None = None
) -> tuple[str, ...]:
    """Add noninteractive, no-hook and no-external-diff controls to fixed argv."""
    disabled_hooks = hooks_path or (
        Path(tempfile.gettempdir()) / "cid-git-hooks-disabled"
    )
    return (
        "git",
        "--no-pager",
        "-c",
        "core.pager=cat",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "diff.external=",
        "-c",
        f"core.hooksPath={disabled_hooks}",
        *arguments,
    )


def safe_git_env() -> dict[str, str]:
    """Remove inherited Git overrides and provide fixed noninteractive values."""
    result = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    result.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
            "PAGER": "cat",
            "GIT_OPTIONAL_LOCKS": "0",
        }
    )
    return result


def validate_commit_sha(value: str) -> str:
    if not _SHA_PATTERN.fullmatch(value):
        raise ValueError("commit must be 7 to 40 hexadecimal characters")
    return value


def parse_name_status_z(data: bytes) -> tuple[ChangedFileV1, ...]:
    """Parse `git --name-status -z` output without splitting on path text."""
    fields = data.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    output: list[ChangedFileV1] = []
    index = 0
    while index < len(fields):
        raw_status = fields[index].decode("ascii", errors="strict")
        index += 1
        code = raw_status[:1]
        if code in {"R", "C"}:
            if index + 1 >= len(fields):
                raise ValueError("truncated rename/copy record")
            previous = fields[index].decode("utf-8", errors="replace")
            path = fields[index + 1].decode("utf-8", errors="replace")
            index += 2
            status = (
                ChangedFileStatus.RENAMED if code == "R" else ChangedFileStatus.ADDED
            )
        else:
            if index >= len(fields):
                raise ValueError("truncated changed-file record")
            path = fields[index].decode("utf-8", errors="replace")
            index += 1
            previous = None
            status = {
                "A": ChangedFileStatus.ADDED,
                "M": ChangedFileStatus.MODIFIED,
                "D": ChangedFileStatus.DELETED,
                "T": ChangedFileStatus.MODIFIED,
            }.get(code)
            if status is None:
                raise ValueError("unsupported Git name-status record")
        output.append(
            ChangedFileV1(
                status=status,
                path=redact_secrets(path).text,
                previous_path=redact_secrets(previous).text
                if previous is not None
                else None,
            )
        )
    return tuple(output)


def _run_git(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[bytes]:
    with tempfile.TemporaryDirectory(prefix="cid-git-hooks-disabled-") as hooks_path:
        return subprocess.run(
            build_git_argv(args, hooks_path),
            cwd=repo,
            env=safe_git_env(),
            shell=False,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )


def _unavailable(
    status: RepositoryContextStatus,
    reason: RepositoryReasonCode,
    repo_path: str | None = None,
    lookback: int = DEFAULT_GIT_LOOKBACK,
) -> RepositoryContextV1:
    return RepositoryContextV1(
        status=status,
        repo_path=redact_secrets(repo_path).text if repo_path else None,
        lookback_limit=lookback,
        reason_code=reason,
    )


def _decode_lines(value: bytes) -> list[bytes]:
    records = value.split(b"\0")
    if records and records[-1] == b"":
        records.pop()
    return records


def _parse_log_records(value: bytes) -> tuple[tuple[str, str, str, str], ...]:
    fields = _decode_lines(value)
    if len(fields) % 4:
        raise ValueError("malformed Git log metadata")
    records = []
    for index in range(0, len(fields), 4):
        records.append(
            tuple(
                field.decode("utf-8", errors="replace")
                for field in fields[index : index + 4]
            )
        )
    return tuple(records)


def collect_repository_context(
    repo_path: str | None,
    commit_sha: str | None = None,
    lookback: int = DEFAULT_GIT_LOOKBACK,
) -> RepositoryContextV1:
    """Collect local history metadata with fixed read-only Git commands."""
    if repo_path is None:
        return RepositoryContextV1(status=RepositoryContextStatus.NOT_PROVIDED)
    if not 1 <= lookback <= MAX_GIT_LOOKBACK:
        raise ValueError(f"git lookback must be between 1 and {MAX_GIT_LOOKBACK}")
    try:
        root = Path(repo_path).resolve(strict=True)
        if not root.is_dir():
            return _unavailable(
                RepositoryContextStatus.UNAVAILABLE,
                RepositoryReasonCode.PATH_NOT_FOUND,
                repo_path,
                lookback,
            )
    except FileNotFoundError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.PATH_NOT_FOUND,
            repo_path,
            lookback,
        )
    except OSError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.REPOSITORY_UNREADABLE,
            repo_path,
            lookback,
        )

    try:
        worktree = _run_git(root, ("rev-parse", "--is-inside-work-tree"))
    except FileNotFoundError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.GIT_UNAVAILABLE,
            str(root),
            lookback,
        )
    except subprocess.TimeoutExpired:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.GIT_TIMEOUT,
            str(root),
            lookback,
        )
    except OSError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.REPOSITORY_UNREADABLE,
            str(root),
            lookback,
        )
    if worktree.returncode or worktree.stdout.strip() != b"true":
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.NOT_GIT_WORKTREE,
            str(root),
            lookback,
        )

    try:
        top_level = _run_git(root, ("rev-parse", "--show-toplevel"))
    except (OSError, subprocess.TimeoutExpired):
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.REPOSITORY_UNREADABLE,
            str(root),
            lookback,
        )
    if top_level.returncode:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.NOT_GIT_WORKTREE,
            str(root),
            lookback,
        )
    try:
        git_root = Path(
            top_level.stdout.decode("utf-8", errors="strict").strip()
        ).resolve(strict=True)
    except (OSError, UnicodeError):
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.REPOSITORY_UNREADABLE,
            str(root),
            lookback,
        )
    if os.path.normcase(os.path.normpath(str(git_root))) != os.path.normcase(
        os.path.normpath(str(root))
    ):
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.NOT_GIT_WORKTREE,
            str(root),
            lookback,
        )

    try:
        branch_result = _run_git(root, ("symbolic-ref", "--quiet", "--short", "HEAD"))
        shallow_result = _run_git(root, ("rev-parse", "--is-shallow-repository"))
        head_result = _run_git(
            root, ("rev-parse", "--verify", "--end-of-options", "HEAD^{commit}")
        )
    except FileNotFoundError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.GIT_UNAVAILABLE,
            str(root),
            lookback,
        )
    except subprocess.TimeoutExpired:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.GIT_TIMEOUT,
            str(root),
            lookback,
        )
    except OSError:
        return _unavailable(
            RepositoryContextStatus.UNAVAILABLE,
            RepositoryReasonCode.REPOSITORY_UNREADABLE,
            str(root),
            lookback,
        )

    if head_result.returncode:
        return RepositoryContextV1(
            status=RepositoryContextStatus.PARTIAL,
            repo_path=redact_secrets(str(root)).text,
            branch=branch_result.stdout.decode("utf-8", errors="replace").strip()
            or None,
            detached=branch_result.returncode != 0,
            shallow=shallow_result.stdout.strip() == b"true",
            lookback_limit=lookback,
            reason_code=RepositoryReasonCode.EMPTY_REPOSITORY,
        )

    anchor = head_result.stdout.decode("ascii", errors="ignore").strip()
    reason: RepositoryReasonCode | None = None
    if commit_sha is not None:
        try:
            requested = validate_commit_sha(commit_sha)
        except ValueError:
            reason = RepositoryReasonCode.INVALID_COMMIT_SHA
        else:
            try:
                resolved = _run_git(
                    root,
                    (
                        "rev-parse",
                        "--verify",
                        "--end-of-options",
                        f"{requested}^{{commit}}",
                    ),
                )
            except subprocess.TimeoutExpired:
                resolved = None
                reason = RepositoryReasonCode.GIT_TIMEOUT
            except OSError:
                resolved = None
                reason = RepositoryReasonCode.GIT_COMMAND_FAILED
            if resolved is not None and resolved.returncode == 0:
                anchor = resolved.stdout.decode("ascii", errors="ignore").strip()
            elif reason is None:
                reason = RepositoryReasonCode.COMMIT_NOT_FOUND

    try:
        log_result = _run_git(
            root,
            (
                "log",
                "-z",
                f"-n{lookback + 1}",
                "--format=%H%x00%h%x00%aI%x00%s",
                "--no-decorate",
                anchor,
                "--",
            ),
        )
    except subprocess.TimeoutExpired:
        return _unavailable(
            RepositoryContextStatus.PARTIAL,
            RepositoryReasonCode.GIT_TIMEOUT,
            str(root),
            lookback,
        )
    except OSError:
        return _unavailable(
            RepositoryContextStatus.PARTIAL,
            RepositoryReasonCode.GIT_COMMAND_FAILED,
            str(root),
            lookback,
        )
    if log_result.returncode:
        return _unavailable(
            RepositoryContextStatus.PARTIAL,
            RepositoryReasonCode.GIT_COMMAND_FAILED,
            str(root),
            lookback,
        )
    try:
        raw_records = _parse_log_records(log_result.stdout)
    except ValueError:
        return _unavailable(
            RepositoryContextStatus.PARTIAL,
            RepositoryReasonCode.GIT_COMMAND_FAILED,
            str(root),
            lookback,
        )
    truncated = len(raw_records) > lookback
    selected = raw_records[:lookback]

    commits: list[CommitSummaryV1] = []
    try:
        for full_sha, short_sha, author_date, subject in selected:
            changes = _run_git(
                root,
                (
                    "diff-tree",
                    "--root",
                    "--no-commit-id",
                    "--name-status",
                    "-r",
                    "-M",
                    "-z",
                    "--no-ext-diff",
                    "--no-textconv",
                    full_sha,
                    "--",
                ),
            )
            if changes.returncode:
                raise ValueError("Git diff metadata failed")
            commits.append(
                CommitSummaryV1(
                    commit_sha=full_sha,
                    short_sha=short_sha,
                    author_date=author_date,
                    subject=redact_secrets(subject).text,
                    changed_files=parse_name_status_z(changes.stdout),
                )
            )
    except subprocess.TimeoutExpired:
        reason = reason or RepositoryReasonCode.GIT_TIMEOUT
    except (OSError, ValueError):
        reason = reason or RepositoryReasonCode.GIT_COMMAND_FAILED

    workflow_directory = root / ".github" / "workflows"
    workflow_files: tuple[str, ...] = ()
    try:
        workflow_files = tuple(
            sorted(
                {
                    redact_secrets(f".github/workflows/{item.name}").text
                    for item in workflow_directory.iterdir()
                    if item.is_file()
                }
            )
        )
    except FileNotFoundError:
        pass
    except OSError:
        reason = reason or RepositoryReasonCode.REPOSITORY_UNREADABLE
    shallow = shallow_result.stdout.strip() == b"true"
    warnings = (RepositoryReasonCode.SHALLOW_HISTORY,) if shallow else ()
    if truncated:
        warnings += (RepositoryReasonCode.TRUNCATED_HISTORY,)
    status = (
        RepositoryContextStatus.PARTIAL
        if reason or shallow or truncated
        else RepositoryContextStatus.AVAILABLE
    )
    return RepositoryContextV1(
        status=status,
        repo_path=redact_secrets(str(root)).text,
        branch=branch_result.stdout.decode("utf-8", errors="replace").strip() or None,
        detached=branch_result.returncode != 0,
        shallow=shallow,
        truncated_history=truncated,
        anchor_commit_sha=anchor,
        lookback_limit=lookback,
        commits=tuple(commits),
        workflow_files=tuple(sorted(workflow_files)),
        reason_code=reason,
        warning_codes=warnings,
    )

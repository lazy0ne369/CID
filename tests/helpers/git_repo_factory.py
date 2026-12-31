"""Create temporary Git repositories using fixed test-only commands."""

import os
import subprocess
from pathlib import Path


def _git(path: Path, *args: str) -> bytes:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Synthetic Test",
            "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
            "GIT_COMMITTER_NAME": "Synthetic Test",
            "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    result = subprocess.run(
        ("git", *args),
        cwd=path,
        env=env,
        shell=False,
        capture_output=True,
        check=True,
    )
    return result.stdout


def init_repository(path: Path) -> Path:
    path.mkdir(parents=True)
    subprocess.run(
        ("git", "init", "--quiet", str(path)), shell=False, check=True
    )
    _git(path, "config", "user.name", "Synthetic Test")
    _git(path, "config", "user.email", "synthetic@example.invalid")
    return path


def write_file(path: Path, relative: str, content: str) -> None:
    target = path / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def commit_all(path: Path, subject: str) -> str:
    _git(path, "add", "--all", "--")
    _git(path, "commit", "--quiet", "--allow-empty", "-m", subject)
    return _git(path, "rev-parse", "HEAD").decode().strip()


def head_sha(path: Path) -> str:
    return _git(path, "rev-parse", "HEAD").decode().strip()

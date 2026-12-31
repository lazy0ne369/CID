"""Fail-closed runtime command construction and bounded output helpers."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from investigator.redaction import redact_secrets
from investigator.verification.models import VerificationPlanV1


def build_container_argv(
    plan: VerificationPlanV1,
    command: tuple[str, ...],
    container_name: str | None = None,
) -> tuple[str, ...]:
    if not plan.runtime_name or not plan.image_ref:
        raise ValueError("container runtime and local image are required")
    workspace = str(Path(plan.workspace_path).resolve())
    if "," in workspace:
        raise ValueError("workspace path cannot contain a mount delimiter")
    return (
        plan.runtime_name,
        "run",
        "--rm",
        *((f"--name=cid-verify-{container_name}",) if container_name else ()),
        "--pull=never",
        "--network=none",
        "--read-only",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges=true",
        "--memory=512m",
        "--cpus=1.0",
        "--pids-limit=128",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m",
        f"--mount=type=bind,src={workspace},dst=/workspace,readonly",
        "--workdir=/workspace",
        "--env=PYTHONDONTWRITEBYTECODE=1",
        "--entrypoint=python",
        plan.image_ref,
        *command[1:],
    )


def classify_exit(exit_code: int) -> tuple[str, str]:
    return ("passed", "check_passed") if exit_code == 0 else ("failed", "check_failed")


def redact_output(value: str, limit: int) -> tuple[str, bool]:
    sanitized = redact_secrets(value).text
    encoded = sanitized.encode("utf-8", errors="replace")
    truncated = len(encoded) > limit
    clipped = encoded[:limit].decode("utf-8", errors="ignore")
    return clipped, truncated


def find_runtime(which: Callable[[str], str | None] = shutil.which) -> str | None:
    return next((name for name in ("docker", "podman") if which(name)), None)


def run_bounded(
    argv: tuple[str, ...],
    *,
    cwd: str,
    timeout: int,
    limit: int,
    popen_factory: Callable[..., Any],
) -> tuple[int | None, str, str, bool, bool, bool]:
    """Run argv without a shell and drain both pipes while retaining bounded bytes."""
    import subprocess
    import threading

    process = popen_factory(
        argv,
        cwd=cwd,
        shell=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    captures: list[bytearray] = [bytearray(), bytearray()]
    truncated = [False, False]

    def drain(stream: Any, index: int) -> None:
        while chunk := stream.read(8192):
            remaining = limit - len(captures[index])
            if remaining > 0:
                captures[index].extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated[index] = True

    threads = [
        threading.Thread(target=drain, args=(process.stdout, 0), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, 1), daemon=True),
    ]
    for thread in threads:
        thread.start()
    timed_out = False
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        process.wait()
    for thread in threads:
        thread.join()
    values = [part.decode("utf-8", errors="replace") for part in captures]
    safe = [redact_output(value, limit) for value in values]
    return (
        None if timed_out else process.returncode,
        safe[0][0],
        safe[1][0],
        truncated[0] or safe[0][1],
        truncated[1] or safe[1][1],
        timed_out,
    )

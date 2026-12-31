"""Immutable verification plan and run models."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class VerificationPlanV1:
    investigation_id: str
    check_id: Literal["pytest", "ruff"]
    workspace_path: str
    target_path: str
    preflight_argv: tuple[str, ...]
    argv: tuple[str, ...]
    isolation_mode: Literal["container", "host_opt_in"]
    runtime_name: Literal["docker", "podman"] | None = None
    image_ref: str | None = None
    network_mode: Literal["none"] = "none"
    workspace_read_only: bool = True
    root_read_only: bool = True
    tmpfs_path: str = "/tmp"
    tmpfs_size_bytes: int = 64 * 1024 * 1024
    cap_drop: tuple[str, ...] = ("ALL",)
    no_new_privileges: bool = True
    user: str = "65534:65534"
    memory_bytes: int = 512 * 1024 * 1024
    cpus: float = 1.0
    pids_limit: int = 128
    output_limit_bytes_per_stream: int = 1_000_000
    timeout_seconds: int = 60


@dataclass(frozen=True, slots=True)
class VerificationRunV2:
    verification_run_id: str
    investigation_id: str
    check_id: Literal["pytest", "ruff"]
    argv: tuple[str, ...]
    isolation_mode: Literal["container", "host_opt_in"]
    approval_source: Literal["interactive", "flag"]
    started_at: str
    finished_at: str
    duration_ms: int
    exit_code: int | None
    status: Literal["passed", "failed", "inconclusive"]
    stdout_excerpt: str
    stderr_excerpt: str
    stdout_truncated: bool
    stderr_truncated: bool
    reason_code: str

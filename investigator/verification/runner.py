"""Approval-gated orchestration for fixed verification profiles."""

import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from investigator.verification.models import VerificationPlanV1, VerificationRunV2
from investigator.verification.runtime import (
    build_container_argv,
    classify_exit,
    find_runtime,
    run_bounded,
)

Executor = Callable[..., tuple[int | None, str, str, bool, bool, bool]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_executor(argv, *, cwd, timeout, limit):
    return run_bounded(
        argv,
        cwd=cwd,
        timeout=timeout,
        limit=limit,
        popen_factory=subprocess.Popen,
    )


def run_verification(
    plan: VerificationPlanV1,
    *,
    approval_source: str,
    allow_host_execution: bool = False,
    runtime_available: Callable[[str], bool] | None = None,
    image_exists: Callable[[str, str], bool] | None = None,
    executor: Executor | None = None,
    cleanup_container: Callable[[str, str], None] | None = None,
) -> VerificationRunV2:
    """Run one approved profile and return a truthful, bounded run record."""
    started = _now()
    begin = datetime.now(timezone.utc)
    container_token = uuid4().hex
    exec_fn = executor or _default_executor
    status = "inconclusive"
    reason = "runner_error"
    code = None
    stdout = stderr = ""
    out_truncated = err_truncated = False

    try:
        if plan.isolation_mode == "host_opt_in" and not allow_host_execution:
            reason = "sandbox_error"
        elif plan.isolation_mode == "container":
            runtime = plan.runtime_name or find_runtime()
            if runtime is None or not (runtime_available or _runtime_exists)(runtime):
                reason = "container_runtime_unavailable"
            elif not plan.image_ref or not (image_exists or _image_exists)(
                runtime, plan.image_ref
            ):
                reason = "container_image_missing"
            else:
                preflight_name = f"{container_token}-preflight"
                preflight_argv = build_container_argv(
                    plan, plan.preflight_argv, preflight_name
                )
                preflight = exec_fn(
                    preflight_argv,
                    cwd=plan.workspace_path,
                    timeout=plan.timeout_seconds,
                    limit=plan.output_limit_bytes_per_stream,
                )
                if preflight[5]:
                    if cleanup_container is not None:
                        cleanup_container(runtime, preflight_name)
                    elif executor is None:
                        _cleanup_container(runtime, preflight_name)
                    reason = "timeout"
                elif preflight[0] != 0:
                    reason = "check_dependency_missing"
                else:
                    result = exec_fn(
                        build_container_argv(
                            plan, plan.argv, f"{container_token}-check"
                        ),
                        cwd=plan.workspace_path,
                        timeout=plan.timeout_seconds,
                        limit=plan.output_limit_bytes_per_stream,
                    )
                    code, stdout, stderr, out_truncated, err_truncated, timed_out = (
                        result
                    )
                    if timed_out:
                        check_name = f"{container_token}-check"
                        if cleanup_container is not None:
                            cleanup_container(runtime, check_name)
                        elif executor is None:
                            _cleanup_container(runtime, check_name)
                        reason = "timeout"
                    else:
                        status, reason = classify_exit(code if code is not None else 1)
        else:
            preflight = exec_fn(
                plan.preflight_argv,
                cwd=plan.workspace_path,
                timeout=plan.timeout_seconds,
                limit=plan.output_limit_bytes_per_stream,
            )
            if preflight[5]:
                reason = "timeout"
            elif preflight[0] != 0:
                reason = "check_dependency_missing"
            else:
                result = exec_fn(
                    plan.argv,
                    cwd=plan.workspace_path,
                    timeout=plan.timeout_seconds,
                    limit=plan.output_limit_bytes_per_stream,
                )
                code, stdout, stderr, out_truncated, err_truncated, timed_out = result
                if timed_out:
                    reason = "timeout"
                else:
                    status, reason = classify_exit(code if code is not None else 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        reason = "runner_error"

    finished = _now()
    duration = max(0, int((datetime.now(timezone.utc) - begin).total_seconds() * 1000))
    return VerificationRunV2(
        verification_run_id=str(uuid4()),
        investigation_id=plan.investigation_id,
        check_id=plan.check_id,
        argv=plan.argv,
        isolation_mode=plan.isolation_mode,
        approval_source=approval_source,
        started_at=started,
        finished_at=finished,
        duration_ms=duration,
        exit_code=code,
        status=status,
        stdout_excerpt=stdout,
        stderr_excerpt=stderr,
        stdout_truncated=out_truncated,
        stderr_truncated=err_truncated,
        reason_code=reason,
    )


def _runtime_exists(name: str) -> bool:
    return (
        find_runtime(lambda candidate: candidate if candidate == name else None) == name
    )


def _image_exists(runtime: str, image: str) -> bool:
    try:
        result = subprocess.run(
            (runtime, "image", "inspect", image),
            shell=False,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


def _cleanup_container(runtime: str, name: str) -> None:
    try:
        subprocess.run(
            (runtime, "rm", "-f", f"cid-verify-{name}"),
            shell=False,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return

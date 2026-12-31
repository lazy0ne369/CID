from investigator.verification.models import VerificationPlanV1
from investigator.verification.runtime import (
    build_container_argv,
    classify_exit,
    redact_output,
)


def plan() -> VerificationPlanV1:
    return VerificationPlanV1(
        investigation_id="id",
        check_id="pytest",
        workspace_path="C:/workspace",
        target_path="tests",
        preflight_argv=("python", "-m", "pytest", "--version"),
        argv=("python", "-m", "pytest", "-p", "no:cacheprovider", "tests"),
        isolation_mode="container",
        runtime_name="docker",
        image_ref="local/test:latest",
    )


def test_docker_argv_contains_all_required_safety_flags() -> None:
    argv = build_container_argv(plan(), plan().argv)
    for flag in (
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
    ):
        assert flag in argv
    assert "local/test:latest" in argv


def test_podman_argv_uses_the_same_safety_boundary() -> None:
    value = plan()
    podman = VerificationPlanV1(
        investigation_id=value.investigation_id,
        check_id=value.check_id,
        workspace_path=value.workspace_path,
        target_path=value.target_path,
        preflight_argv=value.preflight_argv,
        argv=value.argv,
        isolation_mode="container",
        runtime_name="podman",
        image_ref=value.image_ref,
    )
    argv = build_container_argv(podman, podman.argv)
    assert argv[0] == "podman"
    assert "--network=none" in argv
    assert "--read-only" in argv
    assert "--cap-drop=ALL" in argv


def test_nonzero_and_zero_exit_are_classified_from_exit_code() -> None:
    assert classify_exit(0) == ("passed", "check_passed")
    assert classify_exit(2) == ("failed", "check_failed")


def test_output_is_bounded_and_secret_redacted() -> None:
    text, truncated = redact_output("token=synthetic-secret " + "x" * 20, 16)
    assert truncated is True
    assert "synthetic-secret" not in text


def test_secret_cut_by_output_limit_is_redacted_before_clipping() -> None:
    text, truncated = redact_output("ghp_" + "A" * 80, 12)
    assert truncated is True
    assert text.startswith("[REDACTED:")
    assert "ghp_" not in text


def test_truncated_private_key_output_is_redacted() -> None:
    text, _ = redact_output("-----BEGIN PRIVATE KEY-----\nsynthetic-key-material", 500)
    assert "synthetic-key-material" not in text

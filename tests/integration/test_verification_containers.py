import os
import shutil
import subprocess

import pytest

from investigator.verification.models import VerificationPlanV1
from investigator.verification.profiles import get_profile
from investigator.verification.runner import run_verification
from tests.fixtures.repositories.builders import create_pytest_project


@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_local_container_runtime_verifies_synthetic_fixture(
    runtime: str, tmp_path
) -> None:
    if not shutil.which(runtime):
        pytest.skip(f"{runtime} CLI is not installed; no container was launched")
    image = os.environ.get("CID_TEST_IMAGE")
    if not image:
        pytest.skip("CID_TEST_IMAGE is unset; tests never pull an image")
    try:
        reachable = (
            subprocess.run(
                (runtime, "info"),
                capture_output=True,
                timeout=10,
                shell=False,
                check=False,
            ).returncode
            == 0
        )
        present = (
            subprocess.run(
                (runtime, "image", "inspect", image),
                capture_output=True,
                timeout=10,
                shell=False,
                check=False,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        reachable = present = False
    if not reachable:
        pytest.skip(f"{runtime} daemon is unavailable")
    if not present:
        pytest.skip("configured local image is not present; tests never pull an image")

    workspace = create_pytest_project(
        tmp_path / "passing-project", "def test_passes():\n    assert True\n"
    )
    profile = get_profile("pytest")
    plan = VerificationPlanV1(
        investigation_id="container-fixture",
        check_id="pytest",
        workspace_path=str(workspace),
        target_path="tests",
        preflight_argv=profile.preflight_argv(),
        argv=profile.argv("tests"),
        isolation_mode="container",
        runtime_name=runtime,
        image_ref=image,
        timeout_seconds=60,
    )
    result = run_verification(plan, approval_source="flag")
    if result.reason_code == "check_dependency_missing":
        pytest.skip("configured local image does not include pytest")
    assert (result.status, result.reason_code) == ("passed", "check_passed")

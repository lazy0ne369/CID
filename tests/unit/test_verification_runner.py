from investigator.verification.models import VerificationPlanV1
from investigator.verification.runner import run_verification


def make_plan(*, mode="container", runtime="docker", image="local/image"):
    return VerificationPlanV1(
        investigation_id="investigation-1",
        check_id="pytest",
        workspace_path=".",
        target_path="tests",
        preflight_argv=("python", "-m", "pytest", "--version"),
        argv=("python", "-m", "pytest", "-p", "no:cacheprovider", "tests"),
        isolation_mode=mode,
        runtime_name=runtime,
        image_ref=image,
    )


def test_nonzero_check_is_failed_and_zero_is_passed():
    outcomes = iter(
        [
            (0, "pytest 9", "", False, False, False),
            (1, "failed", "", False, False, False),
        ]
    )
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: True,
        executor=lambda *_args, **_kwargs: next(outcomes),
    )
    assert run.status == "failed"
    assert run.reason_code == "check_failed"


def test_runtime_unavailable_is_inconclusive():
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: False,
    )
    assert run.status == "inconclusive"
    assert run.reason_code == "container_runtime_unavailable"


def test_missing_image_is_inconclusive_without_execution():
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: False,
        executor=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("must not run")
        ),
    )
    assert run.reason_code == "container_image_missing"


def test_timeout_is_inconclusive():
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: True,
        executor=lambda *_args, **_kwargs: (None, "", "", False, False, True),
    )
    assert run.status == "inconclusive"
    assert run.reason_code == "timeout"


def test_missing_profile_dependency_is_inconclusive():
    calls = iter([(1, "", "No module", False, False, False)])
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: True,
        executor=lambda *_args, **_kwargs: next(calls),
    )
    assert run.reason_code == "check_dependency_missing"


def test_executor_error_is_inconclusive():
    def fail(*_args, **_kwargs):
        raise OSError("synthetic runner failure")

    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: True,
        executor=fail,
    )
    assert run.status == "inconclusive"
    assert run.reason_code == "runner_error"


def test_timeout_requests_container_cleanup():
    calls = iter(
        [(0, "pytest", "", False, False, False), (None, "", "", False, False, True)]
    )
    cleaned = []
    run = run_verification(
        make_plan(),
        approval_source="flag",
        runtime_available=lambda _name: True,
        image_exists=lambda _name, _image: True,
        executor=lambda *_args, **_kwargs: next(calls),
        cleanup_container=lambda runtime, name: cleaned.append((runtime, name)),
    )
    assert run.reason_code == "timeout"
    assert len(cleaned) == 1
    assert cleaned[0][0] == "docker"
    assert cleaned[0][1].endswith("-check")

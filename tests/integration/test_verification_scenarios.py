from investigator.verification.models import VerificationPlanV1
from investigator.verification.profiles import get_profile
from investigator.verification.runner import run_verification
from tests.fixtures.repositories.builders import create_pytest_project


def make_plan(path, target: str) -> VerificationPlanV1:
    profile = get_profile("pytest")
    return VerificationPlanV1(
        investigation_id="scenario",
        check_id="pytest",
        workspace_path=str(path),
        target_path=target,
        preflight_argv=profile.preflight_argv(),
        argv=profile.argv(target),
        isolation_mode="host_opt_in",
    )


def test_dynamic_passing_and_failing_projects_map_from_actual_exit_codes(tmp_path):
    failing = create_pytest_project(tmp_path / "failing", "assert 1 == 0\n")
    passing = create_pytest_project(tmp_path / "passing", "assert 1 == 1\n")

    def run(path, exit_code):
        calls = iter(
            [
                (0, "pytest", "", False, False, False),
                (exit_code, "", "", False, False, False),
            ]
        )
        return run_verification(
            make_plan(path, "tests"),
            approval_source="flag",
            allow_host_execution=True,
            executor=lambda *_args, **_kwargs: next(calls),
        )

    assert run(failing, 1).status == "failed"
    assert run(passing, 0).status == "passed"

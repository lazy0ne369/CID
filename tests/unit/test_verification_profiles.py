import pytest

from investigator.verification.approval import request_approval
from investigator.verification.profiles import get_profile


def test_only_pytest_and_ruff_profiles_are_constructible() -> None:
    assert get_profile("pytest").check_id == "pytest"
    assert get_profile("ruff").check_id == "ruff"


def test_arbitrary_command_is_not_a_profile() -> None:
    with pytest.raises(ValueError):
        get_profile("python malicious.py")


def test_log_injected_command_does_not_change_argv() -> None:
    assert get_profile("pytest").argv("tests") == (
        "python",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "tests",
    )


def test_model_text_cannot_supply_profile_or_approval() -> None:
    with pytest.raises(ValueError):
        get_profile("run rm -rf /")
    assert request_approval(interactive=False, approved_flag=False) is None

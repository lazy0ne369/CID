import pytest

from investigator.lifecycle import transition_status


@pytest.mark.parametrize(
    ("current", "target"),
    [("created", "processing"), ("processing", "completed"), ("processing", "failed")],
)
def test_allowed_lifecycle_transitions(current: str, target: str) -> None:
    assert transition_status(current, target) == target


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("created", "completed"),
        ("created", "failed"),
        ("processing", "created"),
        ("completed", "processing"),
        ("failed", "processing"),
        ("completed", "failed"),
    ],
)
def test_invalid_lifecycle_transitions_are_rejected(current: str, target: str) -> None:
    with pytest.raises(ValueError, match="invalid investigation status transition"):
        transition_status(current, target)

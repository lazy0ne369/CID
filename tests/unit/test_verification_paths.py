import pytest

from investigator.verification.paths import validate_target


@pytest.mark.parametrize("target", ["../outside", "tests;whoami", "tests|x", "tests`x"])
def test_rejects_unsafe_target_text(tmp_path, target: str) -> None:
    with pytest.raises(ValueError):
        validate_target(tmp_path, target)


def test_accepts_existing_relative_target(tmp_path) -> None:
    (tmp_path / "tests").mkdir()
    assert validate_target(tmp_path, "tests") == (tmp_path.resolve(), "tests")


def test_missing_workspace_or_target_is_a_validation_error(tmp_path) -> None:
    with pytest.raises(ValueError, match="workspace"):
        validate_target(tmp_path / "missing", "tests")
    with pytest.raises(ValueError, match="target"):
        validate_target(tmp_path, "missing")


def test_rejects_symlink_escape(tmp_path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    link = tmp_path / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is unavailable")
    with pytest.raises(ValueError):
        validate_target(tmp_path, "escape")

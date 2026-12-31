"""Build small temporary Python projects without nested Git repositories."""

from pathlib import Path


def create_pytest_project(root: Path, test_source: str) -> Path:
    root.mkdir(parents=True)
    tests = root / "tests"
    tests.mkdir()
    (root / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\ntestpaths = ['tests']\n", encoding="utf-8"
    )
    (tests / "test_fixture.py").write_text(test_source, encoding="utf-8")
    return root

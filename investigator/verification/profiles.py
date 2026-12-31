"""Fixed verification profiles; callers cannot provide executable text."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class CheckProfileV1:
    check_id: Literal["pytest", "ruff"]
    display_name: str
    module: str
    target_default: str

    def preflight_argv(self, executable: str = "python") -> tuple[str, ...]:
        return (executable, "-m", self.module, "--version")

    def argv(self, target: str, executable: str = "python") -> tuple[str, ...]:
        if self.check_id == "pytest":
            return (executable, "-m", "pytest", "-p", "no:cacheprovider", target)
        return (executable, "-m", "ruff", "check", target)


_PROFILES = {
    "pytest": CheckProfileV1("pytest", "pytest", "pytest", "tests"),
    "ruff": CheckProfileV1("ruff", "ruff", "ruff", "."),
}


def get_profile(check_id: str) -> CheckProfileV1:
    try:
        return _PROFILES[check_id]
    except KeyError as error:
        raise ValueError("unsupported verification profile") from error

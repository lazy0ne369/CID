"""Validate target paths without interpreting them as command text."""

from pathlib import Path

_FORBIDDEN = set(";|&$<>\\`\"'()")


def validate_target(workspace: str | Path, target: str) -> tuple[Path, str]:
    try:
        root = Path(workspace).resolve(strict=True)
    except OSError as error:
        raise ValueError("workspace does not exist or is unreadable") from error
    if not target or "\x00" in target or "\n" in target or "\r" in target:
        raise ValueError("invalid target")
    if any(character in _FORBIDDEN for character in target):
        raise ValueError("unsafe target")
    relative = Path(target)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("target must be a relative path under the workspace")
    try:
        resolved = (root / relative).resolve(strict=True)
    except OSError as error:
        raise ValueError("target does not exist or is unreadable") from error
    if resolved != root and root not in resolved.parents:
        raise ValueError("target escapes workspace")
    if not resolved.exists():
        raise ValueError("target does not exist")
    return root, relative.as_posix()

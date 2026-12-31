"""Explicit interactive and noninteractive execution approval."""

from collections.abc import Callable


def request_approval(
    *,
    interactive: bool,
    approved_flag: bool,
    prompt: Callable[[str], str] = input,
) -> str | None:
    if interactive:
        return (
            "interactive"
            if prompt("Run this verification? [y/N] ").lower() == "y"
            else None
        )
    return "flag" if approved_flag else None

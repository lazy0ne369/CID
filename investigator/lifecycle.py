"""Investigation lifecycle transition rules."""

from typing import Literal

InvestigationStatus = Literal["created", "processing", "completed", "failed"]

_TRANSITIONS: dict[InvestigationStatus, frozenset[InvestigationStatus]] = {
    "created": frozenset({"processing"}),
    "processing": frozenset({"completed", "failed"}),
    "completed": frozenset(),
    "failed": frozenset(),
}


def transition_status(
    current: InvestigationStatus, target: InvestigationStatus
) -> InvestigationStatus:
    """Return the target status when the lifecycle transition is valid."""
    if target not in _TRANSITIONS[current]:
        raise ValueError(
            f"invalid investigation status transition: {current} -> {target}"
        )
    return target

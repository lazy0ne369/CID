"""Line-aligned normalization for Phase 2 redacted log input."""

import re

from investigator.input_model import InvestigationInputV1
from investigator.result_model import NormalizedLogV1

_LINE_ENDINGS = re.compile(r"\r\n|\r")
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")


def normalize_log(value: InvestigationInputV1) -> NormalizedLogV1:
    """Normalize line endings without changing the redacted display view."""
    display = _LINE_ENDINGS.sub("\n", value.log.redacted_text)
    matching = _ANSI.sub("", display)
    count = 0 if not display else display.count("\n") + (not display.endswith("\n"))
    return NormalizedLogV1(display, matching, int(count))

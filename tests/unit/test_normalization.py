from investigator.input_model import InvestigationInputV1, LogInputV1
from investigator.normalization import normalize_log


def _input(text: str) -> InvestigationInputV1:
    return InvestigationInputV1(
        log=LogInputV1(
            source="file",
            source_path="synthetic.log",
            format="github_actions",
            redacted_text=text,
        )
    )


def test_normalizes_line_endings_and_strips_ansi_only_for_matching() -> None:
    result = normalize_log(_input("one\r\ntwo\r\n\x1b[31mERROR\x1b[0m\rthree"))

    assert result.display_text == "one\ntwo\n\x1b[31mERROR\x1b[0m\nthree"
    assert result.matching_text == "one\ntwo\nERROR\nthree"
    assert result.line_count == 4


def test_empty_normalized_log_has_zero_lines() -> None:
    result = normalize_log(_input(""))

    assert result.display_text == ""
    assert result.matching_text == ""
    assert result.line_count == 0

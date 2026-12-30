from investigator.evidence import collect_evidence
from investigator.input_model import InvestigationInputV1, LogInputV1
from investigator.normalization import normalize_log
from investigator.parsing import extract_findings, parse_steps


def test_evidence_uses_bounded_context_and_redacted_display_text() -> None:
    text = (
        "before 1\nbefore 2\nAssertionError: password=[REDACTED:password]"
        "\nafter 1\nafter 2"
    )
    log = normalize_log(
        InvestigationInputV1(LogInputV1("stdin", None, "plain_text", text))
    )
    findings = extract_findings(log, parse_steps(log))

    evidence = collect_evidence(log, findings, parse_steps(log))

    assert evidence
    assert evidence[0].line_start == 1
    assert evidence[0].line_end == 5
    assert "[REDACTED:password]" in evidence[0].excerpt
    assert evidence[0].finding_ids == (findings[0].finding_id,)


def test_evidence_context_override_is_clamped_at_log_boundary() -> None:
    log = normalize_log(
        InvestigationInputV1(
            LogInputV1("stdin", None, "plain_text", "AssertionError: bad\nlast")
        )
    )
    findings = extract_findings(log, ())
    evidence = collect_evidence(log, findings, (), context_lines=0)

    assert evidence[0].line_start == evidence[0].line_end == 1

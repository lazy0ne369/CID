from investigator.input_model import (
    InvestigationInputV1,
    LogInputV1,
    RedactionSpanV1,
    RunMetadataV1,
)


def test_v1_input_serializes_optional_context_and_redaction_spans():
    log = LogInputV1(
        source="file",
        source_path="build.log",
        format="plain_text",
        redacted_text="token=[REDACTED:token]",
        redactions=(
            RedactionSpanV1(type="token", start_offset=6, end_offset=21, line_number=1),
        ),
    )
    value = InvestigationInputV1(
        log=log,
        repository_path=None,
        metadata=RunMetadataV1(),
    )

    assert value.to_dict() == {
        "schema_version": 1,
        "log": {
            "source": "file",
            "source_path": "build.log",
            "format": "plain_text",
            "redacted_text": "token=[REDACTED:token]",
            "redactions": [
                {
                    "type": "token",
                    "start_offset": 6,
                    "end_offset": 21,
                    "line_number": 1,
                }
            ],
        },
        "repository_path": None,
        "metadata": {"job": None, "step": None, "commit": None},
    }

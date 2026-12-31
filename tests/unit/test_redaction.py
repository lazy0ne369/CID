from investigator.redaction import redact_secrets


def test_redacts_common_synthetic_credentials_without_retaining_values():
    raw = "\n".join(
        [
            "github=ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "aws=AKIAIOSFODNN7EXAMPLE",
            "Authorization: Bearer synthetic-bearer-value",
            "password=synthetic-password secret=synthetic-secret token=synthetic-token",
            "AWS_SECRET_ACCESS_KEY=synthetic-aws-secret",
        ]
    )

    result = redact_secrets(raw)

    assert "ghp_abcdefghijklmnopqrstuvwxyz0123456789" not in result.text
    assert "AKIAIOSFODNN7EXAMPLE" not in result.text
    assert "synthetic-bearer-value" not in result.text
    assert "synthetic-password" not in result.text
    assert "synthetic-secret" not in result.text
    assert "synthetic-token" not in result.text
    assert "synthetic-aws-secret" not in result.text
    assert "[REDACTED:github_pat]" in result.text
    assert "[REDACTED:aws_access_key]" in result.text
    assert "[REDACTED:authorization]" in result.text
    assert "[REDACTED:password]" in result.text
    assert "[REDACTED:secret]" in result.text
    assert "[REDACTED:token]" in result.text
    assert "[REDACTED:aws_secret_key]" in result.text


def test_private_key_redaction_preserves_newline_sequence_and_span_offsets():
    raw = (
        "before\r\n-----BEGIN PRIVATE KEY-----\r\n"
        "synthetic-key-material\r\n-----END PRIVATE KEY-----\r\nafter\n"
    )

    result = redact_secrets(raw)

    assert result.text.count("\r\n") == raw.count("\r\n")
    assert result.text.count("\n") == raw.count("\n")
    assert "synthetic-key-material" not in result.text
    span = next(span for span in result.spans if span.type == "private_key")
    assert result.text[span.start_offset : span.end_offset] == "[REDACTED:private_key]"
    assert span.line_number == 2
    assert result.text.splitlines()[span.line_number - 1] == "[REDACTED:private_key]"


def test_unterminated_private_key_block_is_redacted_to_end_of_output():
    result = redact_secrets("-----BEGIN PRIVATE KEY-----\nsynthetic-key-material")

    assert "synthetic-key-material" not in result.text
    assert result.text == "[REDACTED:private_key]\n"


def test_redaction_spans_point_into_redacted_text():
    result = redact_secrets("token=synthetic-value")

    for span in result.spans:
        assert result.text[span.start_offset : span.end_offset] == "[REDACTED:token]"

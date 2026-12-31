import socket

import pytest

from investigator.reasoning.endpoint import validate_ollama_endpoint
from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
        ("http://127.0.0.1:11434/", "http://127.0.0.1:11434"),
        ("https://127.0.0.1:11434", "https://127.0.0.1:11434"),
        ("http://localhost:11434", "http://localhost:11434"),
        ("http://localhost", "http://localhost"),
        ("http://[::1]:11434", "http://[::1]:11434"),
        ("http://LOCALHOST:11434/", "http://localhost:11434"),
    ],
)
def test_validate_endpoint_accepts_loopback_urls(raw_url: str, expected: str) -> None:
    result = validate_ollama_endpoint(
        raw_url,
        resolver=lambda host, port: [(socket.AF_INET, 0, 0, "", ("127.0.0.1", port))],
    )
    assert result.ok is True
    assert result.canonical_url == expected
    assert result.status is None
    assert result.reason_code is None


@pytest.mark.parametrize(
    ("raw_url", "expected_reason"),
    [
        ("", LocalModelReasonCode.INVALID_URL),
        ("not-a-url", LocalModelReasonCode.UNSUPPORTED_SCHEME),
        ("file:///etc/passwd", LocalModelReasonCode.UNSUPPORTED_SCHEME),
        ("ftp://127.0.0.1:11434", LocalModelReasonCode.UNSUPPORTED_SCHEME),
        (
            "http://user:pass@127.0.0.1:11434",
            LocalModelReasonCode.EMBEDDED_CREDENTIALS,
        ),
        (
            "http://token@localhost:11434",
            LocalModelReasonCode.EMBEDDED_CREDENTIALS,
        ),
        ("http://example.com:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("https://api.openai.com", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://10.0.0.1:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://169.254.169.254:80", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://0.0.0.0:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://127.0.0.2:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://[::ffff:127.0.0.1]:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        ("http://localhost.evil.com:11434", LocalModelReasonCode.NON_LOOPBACK_HOST),
        (
            "http://127.0.0.1:11434/api/chat",
            LocalModelReasonCode.UNEXPECTED_URL_COMPONENT,
        ),
        (
            "http://127.0.0.1:11434?redirect=https://evil.test",
            LocalModelReasonCode.UNEXPECTED_URL_COMPONENT,
        ),
        (
            "http://127.0.0.1:11434#fragment",
            LocalModelReasonCode.UNEXPECTED_URL_COMPONENT,
        ),
        ("http://127.0.0.1:notaport", LocalModelReasonCode.INVALID_URL),
        ("http://127.0.0.1:70000", LocalModelReasonCode.INVALID_URL),
        ("http://127.0.0.1:0", LocalModelReasonCode.INVALID_URL),
    ],
)
def test_validate_endpoint_rejects_unsafe_urls(
    raw_url: str, expected_reason: LocalModelReasonCode
) -> None:
    result = validate_ollama_endpoint(raw_url)
    assert result.ok is False
    assert result.canonical_url is None
    assert result.status == LocalModelStatus.REJECTED_ENDPOINT
    assert result.reason_code == expected_reason


def test_validate_endpoint_rejects_non_loopback_dns_resolution() -> None:
    result = validate_ollama_endpoint(
        "http://localhost:11434",
        resolver=lambda host, port: [
            (socket.AF_INET, 0, 0, "", ("93.184.216.34", port))
        ],
    )
    assert result.ok is False
    assert result.status == LocalModelStatus.REJECTED_ENDPOINT
    assert result.reason_code == LocalModelReasonCode.NON_LOOPBACK_HOST


def test_validate_endpoint_reports_dns_error_as_unavailable() -> None:
    def failing_resolver(host: str, port: int):
        raise socket.gaierror("dns failed")

    result = validate_ollama_endpoint(
        "http://localhost:11434",
        resolver=failing_resolver,
    )
    assert result.ok is False
    assert result.status == LocalModelStatus.UNAVAILABLE
    assert result.reason_code == LocalModelReasonCode.DNS_ERROR

import io
import json
import urllib.error
import urllib.request

from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus
from investigator.reasoning.ollama_client import (
    DEFAULT_MAX_RESPONSE_BYTES,
    OllamaChatClient,
    _NoRedirectHandler,
)


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body
        self.read_sizes: list[int | None] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if size is None or size < 0:
            return self._body
        return self._body[:size]


def test_client_sends_non_streaming_chat_payload_with_json_schema_format() -> None:
    captured: dict[str, object] = {}
    fake_response = _FakeResponse(b'{"message":{"content":"{}"}}')

    class FakeOpener:
        def open(self, req: urllib.request.Request, timeout: float):
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            captured["timeout"] = timeout
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return fake_response

    client = OllamaChatClient(opener=FakeOpener())
    result = client.chat(
        base_url="http://127.0.0.1:11434",
        model="qwen2:0.5b",
        system_prompt="System prompt",
        user_payload='{"findings":[]}',
        timeout_seconds=12,
    )

    assert result.ok is True
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["method"] == "POST"
    assert captured["timeout"] == 12
    body = captured["body"]
    assert body["model"] == "qwen2:0.5b"
    assert body["stream"] is False
    assert isinstance(body["format"], dict)
    assert body["format"]["type"] == "object"
    assert body["options"]["temperature"] == 0.0
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1]["role"] == "user"
    assert fake_response.read_sizes == [DEFAULT_MAX_RESPONSE_BYTES + 1]


def test_no_redirect_handler_blocks_redirects() -> None:
    handler = _NoRedirectHandler()
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat")
    assert (
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.test")
        is None
    )


def test_client_maps_404_redirect_timeout_and_connection_errors_no_retries() -> None:
    def run_with_error(exc: Exception):
        calls = 0

        class FailingOpener:
            def open(self, req, timeout):
                nonlocal calls
                calls += 1
                raise exc

        result = OllamaChatClient(opener=FailingOpener()).chat(
            base_url="http://127.0.0.1:11434",
            model="missing-model",
            system_prompt="sys",
            user_payload="{}",
            timeout_seconds=5,
        )
        assert calls == 1  # zero automatic retries
        return result

    err_404 = urllib.error.HTTPError(
        "http://127.0.0.1:11434/api/chat", 404, "Not Found", {}, io.BytesIO(b"")
    )
    res_404 = run_with_error(err_404)
    assert res_404.status == LocalModelStatus.MODEL_MISSING
    assert res_404.reason_code == LocalModelReasonCode.MODEL_NOT_FOUND

    err_302 = urllib.error.HTTPError(
        "http://127.0.0.1:11434/api/chat", 302, "Found", {}, io.BytesIO(b"")
    )
    res_302 = run_with_error(err_302)
    assert res_302.status == LocalModelStatus.REJECTED_ENDPOINT
    assert res_302.reason_code == LocalModelReasonCode.REDIRECT_BLOCKED

    err_500 = urllib.error.HTTPError(
        "http://127.0.0.1:11434/api/chat", 500, "Server Error", {}, io.BytesIO(b"")
    )
    res_500 = run_with_error(err_500)
    assert res_500.status == LocalModelStatus.INVALID_OUTPUT
    assert res_500.reason_code == LocalModelReasonCode.HTTP_ERROR

    res_timeout = run_with_error(TimeoutError("timed out"))
    assert res_timeout.status == LocalModelStatus.TIMEOUT
    assert res_timeout.reason_code == LocalModelReasonCode.REQUEST_TIMEOUT

    res_conn = run_with_error(urllib.error.URLError(ConnectionRefusedError("refused")))
    assert res_conn.status == LocalModelStatus.UNAVAILABLE
    assert res_conn.reason_code == LocalModelReasonCode.CONNECTION_FAILED

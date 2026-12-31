"""Stdlib-only non-streaming Ollama /api/chat HTTP client."""

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus
from investigator.reasoning.validation import DEFAULT_MAX_RESPONSE_BYTES

DEFAULT_OLLAMA_TIMEOUT_SECONDS = 30
MIN_OLLAMA_TIMEOUT_SECONDS = 1
MAX_OLLAMA_TIMEOUT_SECONDS = 120

RESPONSE_JSON_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "hypotheses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "rationale": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["claim", "rationale", "evidence_ids"],
            },
        },
        "suggested_checks": {"type": "array", "items": {"type": "string"}},
        "stated_limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "explanation",
        "hypotheses",
        "suggested_checks",
        "stated_limitations",
    ],
}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _OpenerProtocol(Protocol):
    def open(self, fullurl: urllib.request.Request, timeout: float): ...


@dataclass(frozen=True, slots=True)
class OllamaRawResponse:
    ok: bool
    body: bytes = b""
    status: LocalModelStatus | None = None
    reason_code: LocalModelReasonCode | None = None


def _build_default_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )


class OllamaChatClient:
    """Loopback HTTP client sending non-streaming structured JSON requests."""

    def __init__(self, opener: _OpenerProtocol | None = None) -> None:
        self._opener = opener if opener is not None else _build_default_opener()

    def chat(
        self,
        *,
        base_url: str,
        model: str,
        system_prompt: str,
        user_payload: str,
        timeout_seconds: int = DEFAULT_OLLAMA_TIMEOUT_SECONDS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> OllamaRawResponse:
        request_body = json.dumps(
            {
                "model": model,
                "stream": False,
                "format": RESPONSE_JSON_SCHEMA,
                "options": {"temperature": 0.0},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_payload},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")

        request = urllib.request.Request(
            url=f"{base_url}/api/chat",
            data=request_body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

        try:
            with self._opener.open(request, timeout=timeout_seconds) as response:
                data = response.read(max_response_bytes + 1)
        except urllib.error.HTTPError as error:
            if 300 <= error.code < 400:
                return OllamaRawResponse(
                    ok=False,
                    status=LocalModelStatus.REJECTED_ENDPOINT,
                    reason_code=LocalModelReasonCode.REDIRECT_BLOCKED,
                )
            if error.code == 404:
                return OllamaRawResponse(
                    ok=False,
                    status=LocalModelStatus.MODEL_MISSING,
                    reason_code=LocalModelReasonCode.MODEL_NOT_FOUND,
                )
            return OllamaRawResponse(
                ok=False,
                status=LocalModelStatus.INVALID_OUTPUT,
                reason_code=LocalModelReasonCode.HTTP_ERROR,
            )
        except TimeoutError:
            return OllamaRawResponse(
                ok=False,
                status=LocalModelStatus.TIMEOUT,
                reason_code=LocalModelReasonCode.REQUEST_TIMEOUT,
            )
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                return OllamaRawResponse(
                    ok=False,
                    status=LocalModelStatus.TIMEOUT,
                    reason_code=LocalModelReasonCode.REQUEST_TIMEOUT,
                )
            return OllamaRawResponse(
                ok=False,
                status=LocalModelStatus.UNAVAILABLE,
                reason_code=LocalModelReasonCode.CONNECTION_FAILED,
            )
        except (OSError, http.client.HTTPException):
            return OllamaRawResponse(
                ok=False,
                status=LocalModelStatus.UNAVAILABLE,
                reason_code=LocalModelReasonCode.CONNECTION_FAILED,
            )

        if len(data) > max_response_bytes:
            return OllamaRawResponse(
                ok=False,
                status=LocalModelStatus.INVALID_OUTPUT,
                reason_code=LocalModelReasonCode.RESPONSE_TOO_LARGE,
            )

        return OllamaRawResponse(ok=True, body=data)

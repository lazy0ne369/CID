import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from investigator.reasoning.adapter import run_local_model_reasoning
from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus
from investigator.result_model import EvidenceItemV1, ExtractedFindingV1, FindingKind


def _sample():
    findings = (
        ExtractedFindingV1(
            finding_id="finding-1",
            kind=FindingKind.DEPENDENCY,
            message="No module named pkg",
            line_number=1,
            step_path=("Tests",),
        ),
    )
    evidence = (
        EvidenceItemV1(
            evidence_id="evidence-1",
            line_start=1,
            line_end=1,
            step_path=("Tests",),
            excerpt="ModuleNotFoundError: No module named 'pkg'",
            finding_ids=("finding-1",),
        ),
    )
    return findings, evidence


def _start_stub(handler_cls):
    server = HTTPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_stub_server_happy_path() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            payload = {
                "model": "qwen2:0.5b",
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "explanation": "Missing package pkg.",
                            "hypotheses": [
                                {
                                    "claim": "pkg not installed",
                                    "rationale": "evidence-1 shows import error",
                                    "evidence_ids": ["evidence-1"],
                                }
                            ],
                            "suggested_checks": ["Check requirements."],
                            "stated_limitations": ["Stub response."],
                        }
                    ),
                },
                "done": True,
            }
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    server, url = _start_stub(Handler)
    try:
        findings, evidence = _sample()
        result = run_local_model_reasoning(
            enabled=True,
            ollama_url=url,
            ollama_model="qwen2:0.5b",
            findings=findings,
            evidence=evidence,
            diagnoses=(),
            unknown_outcome=None,
            correlations=(),
            timeout_seconds=5,
        )
        assert result.status == LocalModelStatus.COMPLETED
        assert result.endpoint == url
        assert result.hypotheses[0].evidence_ids == ("evidence-1",)
    finally:
        server.shutdown()
        server.server_close()


def test_stub_server_redirect_blocked() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            self.send_response(302)
            self.send_header("Location", "https://example.com/steal")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format, *args):
            return

    server, url = _start_stub(Handler)
    try:
        findings, evidence = _sample()
        result = run_local_model_reasoning(
            enabled=True,
            ollama_url=url,
            ollama_model="qwen2:0.5b",
            findings=findings,
            evidence=evidence,
            diagnoses=(),
            unknown_outcome=None,
            correlations=(),
            timeout_seconds=5,
        )
        assert result.status == LocalModelStatus.REJECTED_ENDPOINT
        assert result.reason_code == LocalModelReasonCode.REDIRECT_BLOCKED
    finally:
        server.shutdown()
        server.server_close()


def test_stub_server_404_malformed_oversized_and_timeout() -> None:
    def _drain(handler: BaseHTTPRequestHandler) -> None:
        length = int(handler.headers.get("Content-Length", "0"))
        if length:
            handler.rfile.read(length)

    class Handler404(BaseHTTPRequestHandler):
        def do_POST(self):
            _drain(self)
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format, *args):
            return

    class HandlerBadJson(BaseHTTPRequestHandler):
        def do_POST(self):
            _drain(self)
            data = b"{bad json"
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    class HandlerHuge(BaseHTTPRequestHandler):
        def do_POST(self):
            _drain(self)
            data = b"a" * (262_144 + 1024)
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    class HandlerSlow(BaseHTTPRequestHandler):
        def do_POST(self):
            _drain(self)
            time.sleep(2.5)
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format, *args):
            return

    findings, evidence = _sample()
    cases = (
        (
            Handler404,
            LocalModelStatus.MODEL_MISSING,
            LocalModelReasonCode.MODEL_NOT_FOUND,
        ),
        (
            HandlerBadJson,
            LocalModelStatus.INVALID_OUTPUT,
            LocalModelReasonCode.MALFORMED_JSON,
        ),
        (
            HandlerHuge,
            LocalModelStatus.INVALID_OUTPUT,
            LocalModelReasonCode.RESPONSE_TOO_LARGE,
        ),
        (HandlerSlow, LocalModelStatus.TIMEOUT, LocalModelReasonCode.REQUEST_TIMEOUT),
    )
    for handler_cls, expected_status, expected_reason in cases:
        server, url = _start_stub(handler_cls)
        try:
            result = run_local_model_reasoning(
                enabled=True,
                ollama_url=url,
                ollama_model="qwen2:0.5b",
                findings=findings,
                evidence=evidence,
                diagnoses=(),
                unknown_outcome=None,
                correlations=(),
                timeout_seconds=1,
            )
            assert result.status == expected_status
            assert result.reason_code == expected_reason
        finally:
            server.shutdown()
            server.server_close()


def test_unreachable_loopback_port_falls_back_unavailable() -> None:
    port = _free_port()
    findings, evidence = _sample()
    result = run_local_model_reasoning(
        enabled=True,
        ollama_url=f"http://127.0.0.1:{port}",
        ollama_model="qwen2:0.5b",
        findings=findings,
        evidence=evidence,
        diagnoses=(),
        unknown_outcome=None,
        correlations=(),
        timeout_seconds=5,
    )
    assert result.status == LocalModelStatus.UNAVAILABLE
    assert result.reason_code == LocalModelReasonCode.CONNECTION_FAILED

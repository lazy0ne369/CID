from unittest.mock import patch

from fastapi.testclient import TestClient

from investigator.api.app import create_app
from investigator.api.security import CLIENT_HEADER_NAME, CLIENT_HEADER_VALUE

HEADERS = {
    CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
    "Content-Type": "application/json",
    "Origin": "http://127.0.0.1:5173",
}


def _client(tmp_path) -> TestClient:
    app = create_app(db_path=tmp_path / "api.db")
    return TestClient(app)


def test_health_endpoint_reports_readiness_and_defaults(tmp_path) -> None:
    client = _client(tmp_path)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["db_ready"] is True
    assert body["schema_version"] == 4
    assert body["local_model_default_enabled"] is False
    assert "container_runtime" in body


def test_health_returns_503_when_db_unreachable(tmp_path) -> None:
    client = _client(tmp_path)
    with patch(
        "investigator.api.app.initialize", side_effect=OSError("db unavailable")
    ):
        resp = client.get("/api/v1/health")
    assert resp.status_code == 503
    assert resp.json()["db_ready"] is False


def test_cors_allows_vite_dev_origins_without_wildcards(tmp_path) -> None:
    client = _client(tmp_path)
    resp = client.options(
        "/api/v1/investigations",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type,X-CID-Client",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert resp.headers.get("access-control-allow-credentials") != "true"

    blocked = client.options(
        "/api/v1/investigations",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_mutating_endpoints_enforce_origin_content_type_and_client_header(
    tmp_path,
) -> None:
    client = _client(tmp_path)
    # Missing X-CID-Client header
    r1 = client.post(
        "/api/v1/investigations",
        headers={"Content-Type": "application/json"},
        json={"log_text": "plain output"},
    )
    assert r1.status_code == 403
    assert r1.json()["code"] == "missing_client_header"

    # Untrusted Origin
    r2 = client.post(
        "/api/v1/investigations",
        headers={
            CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
            "Content-Type": "application/json",
            "Origin": "https://evil.example",
        },
        json={"log_text": "plain output"},
    )
    assert r2.status_code == 403
    assert r2.json()["code"] == "invalid_origin"

    # Wrong Content-Type
    r3 = client.post(
        "/api/v1/investigations",
        headers={
            CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE,
            "Content-Type": "text/plain",
        },
        content="plain output",
    )
    assert r3.status_code == 415
    assert r3.json()["code"] == "unsupported_media_type"


def test_investigation_crud_pagination_redaction_and_413(tmp_path) -> None:
    client = _client(tmp_path)

    # Empty log -> 400
    empty_resp = client.post(
        "/api/v1/investigations",
        headers=HEADERS,
        json={"log_text": ""},
    )
    assert empty_resp.status_code == 400
    assert empty_resp.json()["code"] == "empty_log"

    # Oversized log -> 413 log_too_large
    huge_resp = client.post(
        "/api/v1/investigations",
        headers=HEADERS,
        json={"log_text": "a" * 5_000_001},
    )
    assert huge_resp.status_code == 413
    assert huge_resp.json()["code"] == "log_too_large"

    # Valid creation with secret redaction & local model disabled by default
    create_resp = client.post(
        "/api/v1/investigations",
        headers=HEADERS,
        json={
            "log_text": (
                "ModuleNotFoundError: No module named 'demo'\n"
                "Authorization: Bearer synthetic-api-secret-999\n"
            ),
            "job": "tests",
        },
    )
    assert create_resp.status_code == 201
    report = create_resp.json()
    assert report["schema_version"] == 6
    assert report["input"]["schema_version"] == 1
    assert report["local_model_reasoning"]["enabled"] is False
    assert report["local_model_reasoning"]["status"] == "disabled"
    assert "synthetic-api-secret-999" not in create_resp.text
    inv_id = report["investigation"]["investigation_id"]

    # Paginated list
    list_resp = client.get("/api/v1/investigations?limit=10&offset=0")
    assert list_resp.status_code == 200
    list_body = list_resp.json()
    assert list_body["total"] == 1
    assert list_body["limit"] == 10
    assert list_body["offset"] == 0
    assert list_body["items"][0]["investigation_id"] == inv_id

    # Invalid limit > 200 rejected
    assert client.get("/api/v1/investigations?limit=201").status_code == 422

    # Get full report & diagnosis view
    get_resp = client.get(f"/api/v1/investigations/{inv_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["investigation"]["investigation_id"] == inv_id

    diag_resp = client.get(f"/api/v1/investigations/{inv_id}/diagnosis")
    assert diag_resp.status_code == 200
    diag = diag_resp.json()
    assert diag["investigation_id"] == inv_id
    assert "diagnoses" in diag
    assert "recommendations" in diag
    assert "correlations" in diag
    assert "evidence" in diag

    # Delete 204 then 404
    del_resp = client.delete(
        f"/api/v1/investigations/{inv_id}",
        headers={CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE},
    )
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/investigations/{inv_id}").status_code == 404
    assert client.get(f"/api/v1/investigations/{inv_id}/diagnosis").status_code == 404
    assert (
        client.delete(
            f"/api/v1/investigations/{inv_id}",
            headers={CLIENT_HEADER_NAME: CLIENT_HEADER_VALUE},
        ).status_code
        == 404
    )


def test_internal_error_is_sanitized_without_stack_trace_or_secrets(tmp_path) -> None:
    app = create_app(db_path=tmp_path / "api.db")
    client = TestClient(app, raise_server_exceptions=False)
    with patch(
        "investigator.api.app.build_report",
        side_effect=RuntimeError("boom password=top-secret-traceback"),
    ):
        resp = client.post(
            "/api/v1/investigations",
            headers=HEADERS,
            json={"log_text": "normal failure line\n"},
        )
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "internal_error"
    assert "top-secret-traceback" not in resp.text
    assert "Traceback" not in resp.text

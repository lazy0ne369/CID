import pytest

from investigator.api.plan_store import PlanStore
from investigator.api.security import (
    ALLOWED_DEV_ORIGINS,
    CLIENT_HEADER_NAME,
    CLIENT_HEADER_VALUE,
    is_allowed_origin,
    validate_bind_host,
)
from investigator.verification.models import VerificationPlanV1


def _sample_plan(investigation_id: str = "inv-1") -> VerificationPlanV1:
    return VerificationPlanV1(
        investigation_id=investigation_id,
        check_id="pytest",
        workspace_path="C:/synthetic/repo",
        target_path="tests",
        preflight_argv=("python", "-m", "pytest", "--version"),
        argv=("python", "-m", "pytest", "tests"),
        isolation_mode="container",
        runtime_name=None,
        image_ref="local/python:test",
        timeout_seconds=60,
    )


def test_bind_host_allows_only_loopback() -> None:
    assert validate_bind_host("127.0.0.1") == "127.0.0.1"
    with pytest.raises(ValueError, match="loopback"):
        validate_bind_host("0.0.0.0")
    with pytest.raises(ValueError, match="loopback"):
        validate_bind_host("192.168.1.5")


def test_origin_validation_allows_vite_dev_and_same_origin_only() -> None:
    assert ALLOWED_DEV_ORIGINS == frozenset(
        {"http://127.0.0.1:5173", "http://localhost:5173"}
    )
    assert is_allowed_origin("http://127.0.0.1:5173", host_header="127.0.0.1:8000")
    assert is_allowed_origin("http://localhost:5173", host_header="127.0.0.1:8000")
    assert is_allowed_origin("http://127.0.0.1:8000", host_header="127.0.0.1:8000")
    assert not is_allowed_origin("https://evil.example", host_header="127.0.0.1:8000")
    assert not is_allowed_origin("http://127.0.0.1:9999", host_header="127.0.0.1:8000")
    assert CLIENT_HEADER_NAME == "X-CID-Client"
    assert CLIENT_HEADER_VALUE == "local-ui"


def test_plan_store_enforces_single_use_ttl_and_hash_match() -> None:
    now = [1000.0]
    store = PlanStore(ttl_seconds=300, clock=lambda: now[0])
    record = store.create(_sample_plan("inv-1"))

    assert record.plan_id
    assert len(record.plan_hash) == 64

    # Mismatched hash does not consume the plan.
    status, _ = store.consume(
        investigation_id="inv-1",
        plan_id=record.plan_id,
        plan_hash="0" * 64,
    )
    assert status == "plan_mismatch"

    # Mismatched investigation id does not consume the plan.
    status, _ = store.consume(
        investigation_id="inv-other",
        plan_id=record.plan_id,
        plan_hash=record.plan_hash,
    )
    assert status == "plan_mismatch"

    # Valid consume succeeds once.
    status, consumed = store.consume(
        investigation_id="inv-1",
        plan_id=record.plan_id,
        plan_hash=record.plan_hash,
    )
    assert status == "ok"
    assert consumed is not None
    assert consumed.check_id == "pytest"

    # Second consume fails as reused.
    status, _ = store.consume(
        investigation_id="inv-1",
        plan_id=record.plan_id,
        plan_hash=record.plan_hash,
    )
    assert status == "plan_reused"

    # Expired plan fails cleanly.
    record2 = store.create(_sample_plan("inv-1"))
    now[0] += 301.0
    status, _ = store.consume(
        investigation_id="inv-1",
        plan_id=record2.plan_id,
        plan_hash=record2.plan_hash,
    )
    assert status == "plan_expired"

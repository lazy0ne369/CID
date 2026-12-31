"""In-memory single-use TTL store for dry-run verification plans."""

import hashlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from investigator.verification.models import VerificationPlanV1

DEFAULT_PLAN_TTL_SECONDS = 300


def plan_to_dict(plan: VerificationPlanV1) -> dict[str, object]:
    """Serialize VerificationPlanV1 to a JSON-compatible dictionary."""
    return {
        "investigation_id": plan.investigation_id,
        "check_id": plan.check_id,
        "workspace_path": plan.workspace_path,
        "target_path": plan.target_path,
        "preflight_argv": list(plan.preflight_argv),
        "argv": list(plan.argv),
        "isolation_mode": plan.isolation_mode,
        "runtime_name": plan.runtime_name,
        "image_ref": plan.image_ref,
        "network_mode": plan.network_mode,
        "workspace_read_only": plan.workspace_read_only,
        "root_read_only": plan.root_read_only,
        "tmpfs_path": plan.tmpfs_path,
        "tmpfs_size_bytes": plan.tmpfs_size_bytes,
        "cap_drop": list(plan.cap_drop),
        "no_new_privileges": plan.no_new_privileges,
        "user": plan.user,
        "memory_bytes": plan.memory_bytes,
        "cpus": plan.cpus,
        "pids_limit": plan.pids_limit,
        "output_limit_bytes_per_stream": plan.output_limit_bytes_per_stream,
        "timeout_seconds": plan.timeout_seconds,
    }


def _hash_plan(plan: VerificationPlanV1) -> str:
    canonical = json.dumps(plan_to_dict(plan), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class StoredPlanRecord:
    plan_id: str
    plan_hash: str
    investigation_id: str
    plan: VerificationPlanV1
    expires_at_epoch: float
    expires_at: str


class PlanStore:
    """Thread-safe store issuing short-lived, single-use hashed verification plans."""

    def __init__(
        self,
        *,
        ttl_seconds: int = DEFAULT_PLAN_TTL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock if clock is not None else time.time
        self._lock = threading.Lock()
        self._records: dict[str, StoredPlanRecord] = {}
        self._consumed: set[str] = set()

    def create(self, plan: VerificationPlanV1) -> StoredPlanRecord:
        now = self._clock()
        expires_epoch = now + self._ttl_seconds
        expires_iso = (
            datetime.now(timezone.utc) + timedelta(seconds=self._ttl_seconds)
        ).isoformat()
        record = StoredPlanRecord(
            plan_id=str(uuid4()),
            plan_hash=_hash_plan(plan),
            investigation_id=plan.investigation_id,
            plan=plan,
            expires_at_epoch=expires_epoch,
            expires_at=expires_iso,
        )
        with self._lock:
            self._records[record.plan_id] = record
        return record

    def consume(
        self,
        *,
        investigation_id: str,
        plan_id: str,
        plan_hash: str,
    ) -> tuple[str, VerificationPlanV1 | None]:
        with self._lock:
            record = self._records.get(plan_id)
            if record is None:
                return "plan_not_found", None
            if plan_id in self._consumed:
                return "plan_reused", None
            if self._clock() > record.expires_at_epoch:
                return "plan_expired", None
            if (
                record.investigation_id != investigation_id
                or record.plan_hash != plan_hash
            ):
                return "plan_mismatch", None
            self._consumed.add(plan_id)
            return "ok", record.plan

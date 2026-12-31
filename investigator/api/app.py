"""Thin, local-only FastAPI application wrapping the core investigation engine."""

import io
import sqlite3
import sys
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from investigator.api.plan_store import PlanStore, plan_to_dict
from investigator.api.security import (
    ALLOWED_DEV_ORIGINS,
    CLIENT_HEADER_NAME,
    CLIENT_HEADER_VALUE,
    error_body,
    is_allowed_origin,
)
from investigator.ingestion import DEFAULT_MAX_LOG_BYTES, load_log
from investigator.input_model import InvestigationInputV1, RunMetadataV1
from investigator.persistence.schema import LATEST_SCHEMA_VERSION
from investigator.persistence.store import (
    StorageError,
    count_reports,
    delete_report,
    initialize,
    list_reports,
    load_report,
    save_report,
    save_verification_run_v2,
)
from investigator.reasoning import (
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    MAX_OLLAMA_TIMEOUT_SECONDS,
    MIN_OLLAMA_TIMEOUT_SECONDS,
)
from investigator.report_serializer import serialize_report
from investigator.repository import DEFAULT_GIT_LOOKBACK, MAX_GIT_LOOKBACK
from investigator.service import build_report
from investigator.validation import InputValidationError
from investigator.verification.models import VerificationPlanV1, VerificationRunV2
from investigator.verification.paths import validate_target
from investigator.verification.profiles import get_profile
from investigator.verification.runner import run_verification
from investigator.verification.runtime import find_runtime


class CreateInvestigationRequest(BaseModel):
    log_text: str
    source_path: str | None = None
    repository_path: str | None = None
    job: str | None = None
    step: str | None = None
    commit: str | None = None
    context_lines: int = Field(default=2, ge=0, le=20)
    git_lookback: int = Field(default=DEFAULT_GIT_LOOKBACK, ge=1, le=MAX_GIT_LOOKBACK)
    enable_local_model: bool = False
    ollama_url: str | None = None
    ollama_model: str | None = None
    ollama_timeout: int = Field(
        default=DEFAULT_OLLAMA_TIMEOUT_SECONDS,
        ge=MIN_OLLAMA_TIMEOUT_SECONDS,
        le=MAX_OLLAMA_TIMEOUT_SECONDS,
    )


class VerificationPlanRequest(BaseModel):
    check_id: Literal["pytest", "ruff"]
    target: str | None = None
    repo_path: str | None = None
    image: str | None = None
    isolation_mode: Literal["container", "host_opt_in"] = "container"
    timeout_seconds: int = Field(default=60, ge=1, le=300)


class ExecuteVerificationRequest(BaseModel):
    plan_id: str
    plan_hash: str
    confirm_execution: bool = False


def _run_to_dict(run: VerificationRunV2) -> dict[str, object]:
    return {
        "verification_run_id": run.verification_run_id,
        "investigation_id": run.investigation_id,
        "check_id": run.check_id,
        "argv": list(run.argv),
        "isolation_mode": run.isolation_mode,
        "approval_source": run.approval_source,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration_ms": run.duration_ms,
        "exit_code": run.exit_code,
        "status": run.status,
        "stdout_excerpt": run.stdout_excerpt,
        "stderr_excerpt": run.stderr_excerpt,
        "stdout_truncated": run.stdout_truncated,
        "stderr_truncated": run.stderr_truncated,
        "reason_code": run.reason_code,
    }


def create_app(
    *,
    db_path: str | Path | None = None,
    enable_http_host_execution: bool = False,
    static_dir: str | Path | None = None,
    plan_store: PlanStore | None = None,
) -> FastAPI:
    """Create the configured local-only FastAPI application."""
    app = FastAPI(title="CI/CD Failure Investigator Local API", version="0.1.0")
    plans = plan_store if plan_store is not None else PlanStore()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(ALLOWED_DEV_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", CLIENT_HEADER_NAME],
    )

    @app.middleware("http")
    async def guard_mutating_requests(request: Request, call_next):
        if request.method in ("POST", "DELETE"):
            origin = request.headers.get("origin")
            if origin and not is_allowed_origin(
                origin, host_header=request.headers.get("host")
            ):
                return JSONResponse(
                    status_code=403,
                    content=error_body(
                        "invalid_origin",
                        "Origin",
                        "Request origin is not permitted.",
                    ),
                )
            if request.headers.get(CLIENT_HEADER_NAME) != CLIENT_HEADER_VALUE:
                return JSONResponse(
                    status_code=403,
                    content=error_body(
                        "missing_client_header",
                        CLIENT_HEADER_NAME,
                        f"Header {CLIENT_HEADER_NAME}: {CLIENT_HEADER_VALUE} required.",
                    ),
                )
            if request.method == "POST":
                content_type = (request.headers.get("content-type") or "").lower()
                if not content_type.startswith("application/json"):
                    return JSONResponse(
                        status_code=415,
                        content=error_body(
                            "unsupported_media_type",
                            "Content-Type",
                            "Content-Type must be application/json.",
                        ),
                    )
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = first.get("loc", ())
        field = str(loc[-1]) if loc else None
        msg = str(first.get("msg", "Invalid request."))
        return JSONResponse(
            status_code=422,
            content=error_body("validation_error", field, msg),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception):
        return JSONResponse(
            status_code=500,
            content=error_body("internal_error", None, "An internal error occurred."),
        )

    @app.get("/api/v1/health")
    def health() -> JSONResponse:
        runtime = find_runtime()
        try:
            connection = initialize(db_path)
            try:
                version_row = connection.execute(
                    "SELECT max(version) FROM schema_migrations"
                ).fetchone()
                schema_version = (
                    int(version_row[0])
                    if version_row and version_row[0] is not None
                    else LATEST_SCHEMA_VERSION
                )
            finally:
                connection.close()
        except (StorageError, sqlite3.Error, OSError):
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unavailable",
                    "db_ready": False,
                    "schema_version": None,
                    "container_runtime": runtime,
                    "local_model_default_enabled": False,
                },
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "db_ready": True,
                "schema_version": schema_version,
                "container_runtime": runtime,
                "local_model_default_enabled": False,
            },
        )

    @app.post("/api/v1/investigations", status_code=201)
    def create_investigation(payload: CreateInvestigationRequest):
        raw_bytes = payload.log_text.encode("utf-8")
        try:
            log = load_log(
                None,
                DEFAULT_MAX_LOG_BYTES,
                io.BytesIO(raw_bytes),
            )
        except InputValidationError as error:
            status = 413 if error.error.code == "log_too_large" else 400
            return JSONResponse(status_code=status, content=error.error.to_dict())

        input_value = InvestigationInputV1(
            log=log,
            repository_path=payload.repository_path,
            metadata=RunMetadataV1(
                job=payload.job,
                step=payload.step,
                commit=payload.commit,
            ),
        )
        report = build_report(
            input_value,
            context_lines=payload.context_lines,
            git_lookback=payload.git_lookback,
            enable_local_model=payload.enable_local_model,
            ollama_url=payload.ollama_url,
            ollama_model=payload.ollama_model,
            ollama_timeout=payload.ollama_timeout,
        )
        connection = initialize(db_path)
        try:
            save_report(connection, report)
        finally:
            connection.close()
        return JSONResponse(status_code=201, content=serialize_report(report))

    @app.get("/api/v1/investigations")
    def get_investigations(
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, object]:
        connection = initialize(db_path)
        try:
            items = list_reports(connection, limit=limit, offset=offset)
            total = count_reports(connection)
        finally:
            connection.close()
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/v1/investigations/{investigation_id}")
    def get_investigation(investigation_id: str):
        connection = initialize(db_path)
        try:
            report = load_report(connection, investigation_id)
        finally:
            connection.close()
        if report is None:
            return JSONResponse(
                status_code=404,
                content=error_body(
                    "investigation_not_found",
                    "investigation_id",
                    "Investigation not found.",
                ),
            )
        return serialize_report(report)

    @app.get("/api/v1/investigations/{investigation_id}/diagnosis")
    def get_diagnosis(investigation_id: str):
        connection = initialize(db_path)
        try:
            report = load_report(connection, investigation_id)
        finally:
            connection.close()
        if report is None:
            return JSONResponse(
                status_code=404,
                content=error_body(
                    "investigation_not_found",
                    "investigation_id",
                    "Investigation not found.",
                ),
            )
        serialized = serialize_report(report)
        return {
            "investigation_id": investigation_id,
            "lifecycle": serialized["lifecycle"],
            "diagnoses": serialized["diagnoses"],
            "unknown_outcome": serialized["unknown_outcome"],
            "recommendations": serialized["recommendations"],
            "correlations": serialized["correlations"],
            "evidence": serialized["evidence"],
        }

    @app.delete("/api/v1/investigations/{investigation_id}", status_code=204)
    def remove_investigation(investigation_id: str):
        connection = initialize(db_path)
        try:
            deleted = delete_report(connection, investigation_id)
        finally:
            connection.close()
        if not deleted:
            return JSONResponse(
                status_code=404,
                content=error_body(
                    "investigation_not_found",
                    "investigation_id",
                    "Investigation not found.",
                ),
            )
        return Response(status_code=204)

    @app.post("/api/v1/investigations/{investigation_id}/verifications/plan")
    def create_verification_plan(
        investigation_id: str,
        payload: VerificationPlanRequest,
    ):
        if payload.isolation_mode == "host_opt_in" and not enable_http_host_execution:
            return JSONResponse(
                status_code=403,
                content=error_body(
                    "host_execution_disabled",
                    "isolation_mode",
                    "Host execution over HTTP is disabled on this server.",
                ),
            )
        connection = initialize(db_path)
        try:
            report = load_report(connection, investigation_id)
        finally:
            connection.close()
        if report is None:
            return JSONResponse(
                status_code=404,
                content=error_body(
                    "investigation_not_found",
                    "investigation_id",
                    "Investigation not found.",
                ),
            )
        workspace_arg = payload.repo_path or report.input.repository_path
        if not workspace_arg:
            return JSONResponse(
                status_code=400,
                content=error_body(
                    "repository_path_missing",
                    "repo_path",
                    "A local repository path is required.",
                ),
            )
        profile = get_profile(payload.check_id)
        try:
            workspace, target = validate_target(
                workspace_arg, payload.target or profile.target_default
            )
        except ValueError as error:
            return JSONResponse(
                status_code=400,
                content=error_body(
                    "invalid_verification_target",
                    "target",
                    str(error),
                ),
            )
        executable = (
            sys.executable if payload.isolation_mode == "host_opt_in" else "python"
        )
        plan = VerificationPlanV1(
            investigation_id=investigation_id,
            check_id=payload.check_id,
            workspace_path=str(workspace),
            target_path=target,
            preflight_argv=profile.preflight_argv(executable),
            argv=profile.argv(target, executable),
            isolation_mode=payload.isolation_mode,
            runtime_name=find_runtime(),
            image_ref=payload.image,
            timeout_seconds=payload.timeout_seconds,
        )
        record = plans.create(plan)
        return {
            "plan_id": record.plan_id,
            "plan_hash": record.plan_hash,
            "expires_at": record.expires_at,
            "plan": plan_to_dict(plan),
        }

    @app.post("/api/v1/investigations/{investigation_id}/verifications")
    def execute_verification(
        investigation_id: str,
        payload: ExecuteVerificationRequest,
    ):
        if not payload.confirm_execution:
            return JSONResponse(
                status_code=400,
                content=error_body(
                    "execution_not_confirmed",
                    "confirm_execution",
                    "Explicit confirm_execution: true is required.",
                ),
            )
        status, plan = plans.consume(
            investigation_id=investigation_id,
            plan_id=payload.plan_id,
            plan_hash=payload.plan_hash,
        )
        if status != "ok" or plan is None:
            return JSONResponse(
                status_code=409,
                content=error_body(
                    status,
                    "plan_id",
                    "Verification plan is expired, reused, missing, or mismatched.",
                ),
            )
        if plan.isolation_mode == "host_opt_in" and not enable_http_host_execution:
            return JSONResponse(
                status_code=403,
                content=error_body(
                    "host_execution_disabled",
                    "isolation_mode",
                    "Host execution over HTTP is disabled on this server.",
                ),
            )
        run = run_verification(
            plan,
            approval_source="flag",
            allow_host_execution=(
                plan.isolation_mode == "host_opt_in" and enable_http_host_execution
            ),
        )
        connection = initialize(db_path)
        try:
            save_verification_run_v2(connection, run)
        finally:
            connection.close()
        return _run_to_dict(run)

    @app.get("/api/v1/investigations/{investigation_id}/verifications")
    def get_verifications(investigation_id: str):
        connection = initialize(db_path)
        try:
            report = load_report(connection, investigation_id)
        finally:
            connection.close()
        if report is None:
            return JSONResponse(
                status_code=404,
                content=error_body(
                    "investigation_not_found",
                    "investigation_id",
                    "Investigation not found.",
                ),
            )
        serialized = serialize_report(report)
        return {
            "investigation_id": investigation_id,
            "verification_status": serialized["lifecycle"]["verification_status"],
            "verification_runs": serialized["verification_runs"],
        }

    if static_dir is not None:
        static_path = Path(static_dir)
        if static_path.is_dir():
            app.mount(
                "/",
                StaticFiles(directory=str(static_path), html=True),
                name="static",
            )

    return app

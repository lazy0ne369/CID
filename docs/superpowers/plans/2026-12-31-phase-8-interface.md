# Phase 8 Implementation Plan — Local FastAPI Backend & React Web UI

**Status:** Draft — awaiting user approval before writing production code.
**Date:** 2026-12-31
**Spec Authority:** `PROJECT_SPEC.md` (Sections 2, 6, 7, 8, 9 Phase 8 Approved Decisions)

---

## 1. Verified Local Tooling Check
- **Node.js:** `v22.14.0` (`win32 x64` — meets Vite's `20.19+/22.12+` requirement)
- **npm:** `11.21.3`
- **Python web stack (already installed locally):** `fastapi==0.115.12`, `uvicorn==0.34.2`, `httpx==0.28.1`, `pydantic==2.12.5`, `starlette==0.46.2`
- **OS note:** Verified local machine is **Windows 11 x86_64/AMD64** (Intel Core i5-1135G7), not ARM64.

---

## 2. Backend Files to Create / Modify (Minimal, Thin Layer)

### Modified backend files
- `pyproject.toml` — add optional dependency extra `web = ["fastapi==0.115.12", "uvicorn==0.34.2"]` and add `"httpx==0.28.1"` to `dev` (for FastAPI `TestClient`). Core CLI remains free of web dependencies.
- `investigator/persistence/store.py` — extend `list_reports(connection, limit=50, offset=0)` (backward-compatible defaults) plus `count_reports(connection)` for pagination metadata.
- `investigator/cli.py` — reuse extracted `build_report(...)` from `investigator/service.py` (no behavior change to CLI).
- `.github/workflows/ci.yml` — pin `runs-on: ubuntu-24.04` (per approved CI decision); keep core Python lint/test job, and add an optional/standard frontend job (`npm ci`, `npm run lint`/`tsc --noEmit`, `npm test`, `npm run build`).
- `.gitignore` — ensure `frontend/node_modules/` and `frontend/dist/` are ignored.

### New backend files
- `investigator/service.py` — small shared helper housing `build_report(...)` and `build_verification_plan(...)` so CLI and FastAPI share identical validation, redaction, and report-building logic without duplicating code.
- `investigator/api/__init__.py` — exports `create_app`.
- `investigator/api/security.py` — loopback-bind validator (`127.0.0.1` only by default), CORS allowlist constants (`http://127.0.0.1:5173`, `http://localhost:5173`), mutating-request guard (`Origin` check when present, `Content-Type: application/json` for body requests, required `X-CID-Client: local-ui` header), and sanitized error envelope builder (`{"code", "field", "message"}`).
- `investigator/api/plan_store.py` — thread-safe in-memory single-use verification plan store: stores `(plan_id, plan_hash, investigation_id, plan, expires_at, consumed)` with 5-minute TTL (300s), SHA-256 hash over canonical plan fields, atomic consume-once check returning explicit `409` reasons (`plan_expired`, `plan_reused`, `plan_mismatch`, `plan_not_found`).
- `investigator/api/app.py` — FastAPI app factory `create_app(db_path=None, enable_http_host_execution=False, static_dir=None)` registering the 9 `/api/v1` routes, global exception handlers (no stack traces or secret leaks on `500`), and optional same-origin static serving of `frontend/dist`.
- `investigator/api/server.py` — runnable entry point (`python -m investigator.api.server`) strictly binding `127.0.0.1` (default port `8000`, configurable via `--port`), accepting `--db-path`, `--static-dir`, and explicit `--enable-http-host-execution` (default `False`).

### Exact `/api/v1` Route Mapping
1. `GET /api/v1/health` → `200` / `503` with `db_ready`, `schema_version`, `container_runtime`, `local_model_default_enabled: false`.
2. `POST /api/v1/investigations` → `201` canonical `schema_version: 6` report envelope; accepts `{log_text, source_path?, repository_path?, job?, step?, commit?, context_lines?, git_lookback?, enable_local_model?, ollama_url?, ollama_model?, ollama_timeout?}`; enforces `5,000,000`-byte UTF-8 raw cap (`413` `log_too_large`), `400`/`422` validation errors, `local_model` disabled by default.
3. `GET /api/v1/investigations?limit=50&offset=0` → `200` `{items, total, limit, offset}` (`limit` clamped/validated `1..200`, `offset >= 0`).
4. `GET /api/v1/investigations/{investigation_id}` → `200` full report or `404`.
5. `GET /api/v1/investigations/{investigation_id}/diagnosis` → `200` `{investigation_id, lifecycle, diagnoses, unknown_outcome, recommendations, correlations, evidence}` or `404`.
6. `DELETE /api/v1/investigations/{investigation_id}` → `204` No Content or `404`.
7. `POST /api/v1/investigations/{investigation_id}/verifications/plan` → `200` `{plan_id, plan_hash, expires_at, plan}` (read-only dry-run; executes nothing; `403` if `isolation_mode="host_opt_in"` and server lacks `--enable-http-host-execution`; `400`/`422` for disallowed check/target).
8. `POST /api/v1/investigations/{investigation_id}/verifications` → `200` persisted `VerificationRunV2` JSON; requires exact `{plan_id, plan_hash, confirm_execution: true}`; `409` expired/reused/mismatched; `403` host execution disabled; `400`/`422` invalid input; runs synchronously with bounded timeout.
9. `GET /api/v1/investigations/{investigation_id}/verifications` → `200` `{investigation_id, verification_status, verification_runs}` or `404`.

---

## 3. Frontend Structure (`frontend/` — Vite 8.x + React 19.3.x + TypeScript)

Styled exclusively with **CSS Modules** (`*.module.css`) and **plain CSS custom properties** (`tokens.css`). Zero Tailwind, zero Redux/Zustand/React Query.

```text
frontend/
├── index.html
├── package.json              # react 19.3.x, react-dom 19.3.x, vite 8.x, typescript, vitest, @testing-library/react, jsdom
├── tsconfig.json
├── vite.config.ts            # Vite dev server bound to 127.0.0.1:5173 + Vitest jsdom config + Baseline Widely Available target
└── src/
    ├── main.tsx
    ├── App.tsx               # App shell, semantic landmarks, skip-link, route/view state
    ├── styles/
    │   ├── tokens.css        # High-contrast (>=4.5:1) color, spacing, font, focus-ring, reduced-motion tokens
    │   └── global.css        # Reset, overflow containment (code/log blocks only scroll horizontally)
    ├── api/
    │   ├── types.ts          # TypeScript types matching canonical v6 report & /api/v1 responses
    │   └── client.ts         # Thin fetch wrapper attaching X-CID-Client: local-ui & Content-Type: application/json
    ├── components/
    │   ├── Layout.module.css
    │   ├── StatusBadge.tsx (+ .module.css)          # Text + icon + color (never color-only)
    │   ├── HealthBanner.tsx (+ .module.css)         # Backend/DB/runtime readiness & aria-live status
    │   ├── InvestigationForm.tsx (+ .module.css)    # Log paste/file upload, optional repo/metadata, opt-in local model toggle, validation/413 errors
    │   ├── InvestigationList.tsx (+ .module.css)    # Paginated history list, empty state, delete action
    │   ├── ReportDetail.tsx (+ .module.css)         # Clear 5-band epistemic separation:
    │   │                                            #   1. Observed Facts (steps, findings, evidence excerpts)
    │   │                                            #   2. Deterministic Hypotheses (diagnoses, Git correlations)
    │   │                                            #   3. Optional Local-Model Hypotheses (unverified, citation IDs, fallback reason)
    │   │                                            #   4. Recommendations (advisory)
    │   │                                            #   5. Verification Outcomes (status, run history, stdout/stderr)
    │   ├── EvidenceViewer.tsx (+ .module.css)       # Line-numbered scrollable code/log block
    │   └── VerificationModal.tsx (+ .module.css)    # Two-step Plan → Review → Confirm dialog (focus trap, Escape close)
    └── __tests__/
        ├── apiClient.test.ts
        ├── InvestigationForm.test.tsx
        ├── ReportDetail.test.tsx
        └── VerificationModal.test.tsx
```

---

## 4. Test Strategy (TDD First)

### Backend pytest tests (`tests/integration/test_api_*.py` + `tests/unit/test_api_security.py`)
1. `tests/unit/test_api_security.py` — `Origin` validation (allows loopback Vite dev & same-origin, blocks remote origins), `X-CID-Client: local-ui` enforcement, `Content-Type: application/json` check, `PlanStore` TTL expiry, single-use replay (`409`), hash mismatch (`409`), investigation mismatch (`409`), loopback-only bind safeguard.
2. `tests/integration/test_api_investigations.py` — `GET /api/v1/health` (`200` + `503` DB error), `POST /api/v1/investigations` (`201`, `413 log_too_large`, `400/422`, local model disabled by default, secret redaction, sanitized `500`), `GET` paginated list (`limit`/`offset`, max `200`), `GET /{id}` (`200`/`404`), `GET /{id}/diagnosis` (`200`/`404`), `DELETE /{id}` (`204`/`404` cascade), CORS preflight (no wildcard, `allow_credentials=False`).
3. `tests/integration/test_api_verifications.py` — `POST .../verifications/plan` dry-run executes nothing and returns `plan_id` + `plan_hash`; `POST .../verifications` requires exact match + `confirm_execution: true`, returns `409` on expired/reused/mismatched plan, returns `403` for host execution without `--enable-http-host-execution`, returns `400/422` for disallowed targets/commands, returns `200` persisted run (mocking runner); `GET .../verifications` (`200`/`404`).

### Frontend Vitest + Testing Library tests (`frontend/src/__tests__/`)
- `apiClient.test.ts` — attaches `X-CID-Client: local-ui` and `Content-Type: application/json`, parses `{code, field, message}` errors (including `413`, `409`, `403`).
- `InvestigationForm.test.tsx` — empty/invalid/oversized (`413`) input states, processing `aria-live` state, local model disabled by default.
- `ReportDetail.test.tsx` — verifies all states (completed, partial missing repo, unknown, local model disabled/unavailable, verification `not_run`/`passed`/`failed`/`inconclusive`), non-color status labels, and explicit visual separation between observed facts, deterministic hypotheses, local-model hypotheses, recommendations, and verification outcomes.
- `VerificationModal.test.tsx` — two-step plan preview → confirm flow, keyboard Escape close, focus trap, cancel executes nothing, `409` error handling.

# Architecture Overview

CI/CD Failure Investigator is a **local-first, zero-cost, deterministic-first** tool for investigating failed CI/CD pipeline logs. The CLI is the primary scriptable interface; SQLite persistence, read-only Git correlation, explicit verification, optional loopback Ollama reasoning, FastAPI, and the React web UI are layered cleanly without mandatory paid services or cloud infrastructure.

## Logical Pipeline

```mermaid
flowchart TD
    U[Developer / CI User] --> I[Ingestion & Validation]
    I --> R[Secret Redaction]
    R --> N[Log Normalization]
    N --> P[Step & Finding Parser]
    P --> E[Evidence Collector]
    P --> D[Deterministic Diagnosis Engine]
    E --> D
    G[Read-Only Local Git Context] --> C[Hypothesis Correlator]
    P --> C
    E --> C
    D --> REP[Report Envelope v6]
    C --> REP
    REP -. optional, disabled by default .-> L[Loopback Ollama Adapter]
    L -. cited hypotheses only .-> REP
    REP --> DB[(SQLite migrations 001-004)]
    REP --> CLI[CLI stdout JSON / stderr summary]
    REP --> API[Optional FastAPI /api/v1]
    API --> UI[Optional React + Vite UI]
    UI --> V[Two-Step Verification Plan & Confirm]
    CLI --> V
    V --> RUN[Allowlisted Container / Host Opt-In Runner]
    RUN --> DB
```

## Module Map

| Layer | Modules | Responsibility |
| --- | --- | --- |
| Input & Redaction | `investigator/input_model.py`, `validation.py`, `redaction.py`, `ingestion.py` | Bounded UTF-8 log loading (default 5 MB cap, no silent truncation), format detection (`github_actions` / `plain_text`), typed regex secret redaction preserving line numbers/offsets |
| Parsing & Evidence | `investigator/normalization.py`, `parsing.py`, `evidence.py`, `result_model.py` | CRLF/CR → LF normalization, ANSI stripping in matching view, group boundary parsing (`##[group]` & `::group::`), findings & surrounding context windows |
| Deterministic Diagnosis | `investigator/diagnosis.py` | Specificity-ranked rule engine (`INV-PIP-INSTALL-001`, `INV-MISSING-DEPENDENCY-001`, `INV-PYTHON-RUNTIME-001`, `INV-PYTEST-FAILURE-001`, `INV-COMMAND-EXIT-001`, `INV-UNKNOWN-001`) |
| Git Context & Correlation | `investigator/repository_model.py`, `repository.py`, `correlation.py` | Read-only local Git CLI (`shell=False`, 5s timeout, lookback `1–100`), deterministic correlation rules labeled strictly `relationship: hypothesis` |
| Shared Service & Report Models | `investigator/service.py`, `report_model.py`, `report_serializer.py`, `lifecycle.py` | Shared `build_report(...)` pipeline, versioned immutable report dataclasses (`v3` → `v6`), recursive redaction serializer |
| SQLite Persistence | `investigator/persistence/schema.py`, `store.py` | Stdlib `sqlite3`, `PRAGMA foreign_keys = ON`, forward-only migrations `001`–`004`, pagination (`limit`/`offset`), manual delete cascade |
| Verification Runner | `investigator/verification/` | Fixed `pytest`/`ruff` profiles (`shell=False`), target traversal checks, fail-closed container isolation, explicit approval gate, bounded output capture |
| Optional Local Model | `investigator/reasoning/` | Disabled-by-default stdlib HTTP client targeting loopback Ollama `/api/chat`, proxy/redirect blocking, 12k-char context cap, 256 KB response cap, citation gate |
| Optional Local Web API | `investigator/api/` | Optional `web` extra (`fastapi`, `uvicorn`), strictly loopback-bound (`127.0.0.1:8000`), strict CORS, `X-CID-Client: local-ui`, single-use 5-min TTL verification plans |
| Optional Web UI | `frontend/` | Vite `8.4.6` + React `19.3.1` + TypeScript + CSS Modules; 5-band epistemic separation, WCAG 2.2 AA |

## Report Schema & Migration Evolution

| Report Version | Migration | Added Capability |
| --- | --- | --- |
| `input` `v1` | `001_initial_schema` | Nested unchanged Phase 2 input contract |
| `v3` | `001_initial_schema` | Normalized core SQLite tables, lifecycle statuses, recommendations |
| `v4` | `002_verification_runner_fields` | Phase 6 `verification_runs_v2` provenance & `report_versions` |
| `v5` | `003_repository_context_details` | Expanded Git context metadata & explicit `relationship: hypothesis` |
| `v6` | `004_local_model_reasoning` | Top-level `local_model_reasoning` sibling + `local_model_hypotheses` (no raw prompt stored) |

## Verified Local Environment (2026-12-31)

- OS: Windows 11 Home Single Language (build 26300), x86_64/AMD64 (Intel Core i5-1135G7, 4C/8T)
- RAM: ~11.70 GiB total (~2.23 GiB free at audit sample)
- Python: `3.13.12` (pinned in `pyproject.toml`)
- Core dev tools: `pytest==9.1.1`, `ruff==0.17.8`, `httpx==0.28.1`
- Optional web extra: `fastapi==0.115.12`, `uvicorn==0.34.2`
- Node.js / npm: `v22.14.0` (`win32 x64`) / `11.21.3`
- Frontend: `react@19.3.1`, `react-dom@19.3.1`, `vite@8.4.6`, `vitest@5.1.2`, `jsdom@^26.1.0`, `typescript@^5.9.0`
- Git: `2.53.0.windows.2`
- Optional local model runtime: Ollama `0.17.0` installed (not running during audit; CPU-only, no NPU)
- Absent locally (explicitly skipped): `docker`, `podman`, `semgrep`

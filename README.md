# CI/CD Failure Investigator (CID)

Local-first, zero-cost, evidence-backed investigation for failed CI/CD pipelines.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release: v0.1.1](https://img.shields.io/badge/Release-v0.1.1-green.svg)](https://github.com/lazy0ne369/CID/releases/tag/v0.1.1)
[![Python 3.13.12](https://img.shields.io/badge/Python-3.13.12-3776AB.svg)](pyproject.toml)
[![CI](https://github.com/lazy0ne369/CID/actions/workflows/ci.yml/badge.svg)](https://github.com/lazy0ne369/CID/actions/workflows/ci.yml)

---

## What It Does and Why

Generic log summarizers blur raw log output, inferred causes, and unverified suggestions into a single blob. CID treats CI/CD failure investigation as an auditable workflow: it ingests a failed log, redacts secrets, extracts step and failure evidence, applies deterministic diagnosis rules, correlates changes from local Git history as hypotheses, stores structured reports in SQLite, and gates verification checks behind explicit approval.

Every report strictly separates five layers:

1. **Observed facts** — normalized steps, extracted findings, and line-numbered evidence excerpts.
2. **Deterministic hypotheses** — specificity-ranked diagnosis rules (`INV-*`) and read-only Git correlations (`relationship: hypothesis`).
3. **Optional local-model hypotheses** — disabled by default; cited-only `local_model_hypothesis` entries from loopback Ollama.
4. **Recommendations** — advisory next actions (never executed automatically).
5. **Verified outcomes** — `not_run`, `passed`, `failed`, or `inconclusive`, recorded separately from `diagnosis_status`.

## Core Design Guarantees

- **Zero additional cost:** open-source tooling only; no paid LLM APIs, hosted databases, cloud deployments, Redis, or telemetry.
- **Local-first and CLI-primary:** core investigation, persistence, and verification run offline without web or LLM dependencies.
- **Deterministic baseline:** works identically with no model installed or running; `unknown` / `insufficient_evidence` is emitted when no rule matches.
- **Secret redaction first:** deterministic regexes replace GitHub PATs, AWS keys, Bearer/Authorization headers, generic `password=` / `secret=` / `token=` assignments, and multiline private-key blocks with `[REDACTED:<type>]` before analysis, display, persistence, or outbound prompts.
- **Read-only Git inspection:** fixed read-only Git commands (`shell=False`, 5-second timeout, pager/hooks/fsmonitor/external diff/textconv disabled, lookback `1–100`).
- **Approval-gated verification:** only allowlisted `pytest` and `ruff` profiles execute; untrusted log, commit, or model text can never authorize execution.
- **Loopback-only network boundaries:** FastAPI defaults strictly to `127.0.0.1:8000` (rejects `0.0.0.0`); Ollama allows only `localhost`, `127.0.0.1`, or `::1` with proxies and redirects disabled.

## Architecture Overview

```mermaid
flowchart TD
    U[User / CI Log] --> I[Bounded Ingestion<br/>5 MB default cap]
    I --> R[Secret Redaction]
    R --> N[Normalization & Step / Finding Parser]
    N --> E[Evidence Collector]
    N --> D[Deterministic Diagnosis Engine]
    E --> D
    G[Read-Only Local Git Context] --> C[Hypothesis Correlator]
    N --> C
    E --> C
    D --> REP[Report Envelope v6<br/>nested input v1]
    C --> REP
    REP -. optional, disabled by default .-> L[Loopback Ollama Adapter]
    L -. cited hypotheses only .-> REP
    REP --> DB[(SQLite<br/>migrations 001-004)]
    REP --> CLI[CLI JSON stdout / summary stderr]
    REP --> API[Optional FastAPI /api/v1]
    API --> UI[Optional React + Vite UI]
    CLI --> V[Allowlisted Verification Runner<br/>Docker/Podman or host opt-in]
    UI --> P[Two-Step Plan & Confirm<br/>5-min TTL single-use]
    P --> V
    V --> DB
```

SQLite uses stdlib `sqlite3` with `PRAGMA foreign_keys = ON` and four forward-only migrations: `001_initial_schema`, `002_verification_runner_fields`, `003_repository_context_details`, and `004_local_model_reasoning`.

## Quickstart (CLI, Core Zero-Extra-Dependency Path)

Requires Python `3.13.12` (pinned in [pyproject.toml](pyproject.toml)). No runtime database server, web package, API key, or local LLM is required.

```powershell
# Create and activate a virtual environment (Windows PowerShell)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Optional dev tools (pytest, ruff, httpx)
python -m pip install -e ".[dev]"
```

Run the sanitized sample log without creating a database (`--no-persist`):

```powershell
python -m investigator investigate --log-file ./examples/sample_github_actions_failure.log --no-persist
```

Trimmed real stderr summary from that command (structured JSON report `schema_version: 6` is written to stdout):

```text
Input accepted.
Log source: ./examples/sample_github_actions_failure.log
Log format: github_actions
Repository context: not_provided
Repository correlations: 0
Verification: not_run
Deterministic Findings:
  Diagnosis: missing_dependency (INV-MISSING-DEPENDENCY-001)
  Diagnosis: command_exit_failure (INV-COMMAND-EXIT-001)
Local Model Reasoning: disabled (flag_disabled)
```

### Common CLI Commands

By default, `investigate` persists reports to `.investigator/investigations.db` (override with `--db-path PATH` or disable with `--no-persist`). Logs may also be passed via stdin when `--log-file` is omitted. Omitting a subcommand dispatches to `investigate` for backward compatibility.

```powershell
# Investigate with optional read-only Git context and metadata
python -m investigator investigate --log-file ./build.log --repo-path . --job tests --step pytest --commit <sha> --git-lookback 25

# Manage persisted investigations (manual deletion only)
python -m investigator list
python -m investigator show <investigation-id>
python -m investigator delete <investigation-id>

# Verify an investigation explicitly (never runs during investigate)
python -m investigator verify <investigation-id> --check-id pytest --image <local-image>
python -m investigator verify <investigation-id> --check-id ruff --target . --timeout 60 --allow-host-execution --approve-execution
```

Key `investigate` flags: `--log-file`, `--repo-path`, `--job`, `--step`, `--commit`, `--max-log-bytes` (default `5000000`), `--context-lines` (default `2`), `--git-lookback` (`1–100`, default `10`), `--db-path`, `--no-persist`, `--enable-local-model`, `--ollama-url`, `--ollama-model`, `--ollama-timeout` (`1–120`, default `30`).

## Optional Local Web UI (FastAPI + React/Vite)

Install the optional `web` extra (`fastapi==0.115.12`, `uvicorn==0.34.2`) from the root [pyproject.toml](pyproject.toml):

```powershell
python -m pip install -e ".[web]"

# Start loopback-only API server (default 127.0.0.1:8000; rejects 0.0.0.0)
python -m investigator.api.server --port 8000
```

Optional server flags: `--host` (loopback only, default `127.0.0.1`), `--db-path`, `--static-dir frontend/dist` (same-origin static serving), and `--enable-http-host-execution` (disabled by default).

Run the React `19.3.1` + Vite `8.4.6` + TypeScript UI (requires Node `20.19+` / `22.12+`; styled with CSS Modules and CSS custom properties, no Tailwind or state libraries):

```powershell
cd frontend
npm ci
npm run dev      # http://127.0.0.1:5173 (proxies /api to 127.0.0.1:8000)
npm run build    # outputs frontend/dist
```

**API security rules:** CORS allows only `http://127.0.0.1:5173` and `http://localhost:5173` (`allow_credentials=False`, no wildcards). Mutating requests (`POST`, `DELETE`) validate `Origin` when present and require header `X-CID-Client: local-ui`; `POST` requests also require `Content-Type: application/json`. Single-user local MVP — no authentication is configured, so do not expose beyond loopback.

### `/api/v1` Endpoints

| Method & Route | Purpose | Key Statuses |
| --- | --- | --- |
| `GET /api/v1/health` | DB readiness, schema version, container runtime, default model flag | `200`, `503` |
| `POST /api/v1/investigations` | Run investigation & persist report (5 MB UTF-8 cap; model off by default) | `201`, `400`, `413`, `422` |
| `GET /api/v1/investigations` | Paginated list (`limit` default `50`, max `200`; `offset` default `0`) | `200`, `422` |
| `GET /api/v1/investigations/{investigation_id}` | Full report envelope (`schema_version: 6`) | `200`, `404` |
| `GET /api/v1/investigations/{investigation_id}/diagnosis` | Diagnosis, recommendations, correlations, and linked evidence | `200`, `404` |
| `DELETE /api/v1/investigations/{investigation_id}` | Cascade delete one investigation | `204`, `404` |
| `POST /api/v1/investigations/{investigation_id}/verifications/plan` | Dry-run plan preview + single-use 5-min TTL `plan_id` / `plan_hash` | `200`, `400`, `403`, `404`, `422` |
| `POST /api/v1/investigations/{investigation_id}/verifications` | Execute confirmed plan (`confirm_execution: true`) synchronously | `200`, `400`, `403`, `409`, `422` |
| `GET /api/v1/investigations/{investigation_id}/verifications` | Verification status and persisted run history | `200`, `404` |

## Optional Local Model (Ollama)

Ollama reasoning is **disabled by default** and implemented with Python stdlib HTTP/JSON only (zero extra dependencies). No model name is hardcoded.

```powershell
python -m investigator investigate --log-file ./examples/sample_github_actions_failure.log --enable-local-model --ollama-model qwen2:0.5b
```

- **Flags / optional env vars:** `--ollama-url` / `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`), `--ollama-model` / `OLLAMA_MODEL`, `--ollama-timeout` (`1–120` s, default `30`, zero automatic retries).
- **Safeguards:** exact loopback allowlist (`localhost`, `127.0.0.1`, `::1`) plus DNS resolution check; `http`/`https` only; embedded credentials, query/fragment/non-root paths, HTTP proxies (`ProxyHandler({})`), and redirects rejected.
- **Context & citation gate:** sends only redacted summaries and evidence (`12,000`-character default ceiling with explicit `context_truncated`); `256 KB` response cap; drops fabricated `evidence_ids` (counts `dropped_invalid_citations_count`) and rejects responses with zero valid citations (`invalid_output` / `no_valid_citations`). Model-returned text is redacted and never persisted with raw prompts.
- **Deterministic fallback:** statuses are `disabled`, `completed`, `unavailable`, `model_missing`, `timeout`, `invalid_output`, `rejected_endpoint`, and `skipped_insufficient_context`. Failures never crash or alter `diagnosis_status` or `verification_status`.

## Verification Safety Boundary

Verification never runs during `investigate`. Both CLI (`verify`) and HTTP use a two-step preview-then-confirm contract:

- **Allowlisted profiles only:** fixed `pytest` and `ruff` argv arrays executed with `shell=False`. Target paths are validated strictly inside the workspace root; arbitrary command strings and traversal are rejected.
- **Container default (fail-closed):** detects local Docker or Podman. Uses only an explicitly supplied local image (never pulls). Container flags enforce `--network=none`, `--read-only`, read-only workspace mount, bounded `/tmp` (`64 MB`), `--cap-drop=ALL`, `--security-opt=no-new-privileges`, user `65534:65534`, `512 MB` memory, `1.0` CPU, `128` PIDs, `1,000,000` bytes/stream capture cap, and default `60` s timeout (`1–300` s). If neither runtime is installed, returns `inconclusive` (`container_runtime_unavailable`).
- **Host execution opt-in:** requires explicit `--allow-host-execution` + approval (CLI) or `--enable-http-host-execution` + matching single-use 5-minute TTL `plan_id` / `plan_hash` + `confirm_execution: true` (HTTP).
- **Distinct states:** `not_run` (default/declined), `passed` (exit `0` only), `failed` (non-zero check exit), and `inconclusive` (timeout, missing runtime/image/dependency, sandbox/runner error).

## Evaluation Baseline and Known Limitations

From [docs/evaluation.md](docs/evaluation.md) and [examples/evaluation_report.json](examples/evaluation_report.json) (reproducible via `python examples/run_evaluation.py --check`):

| Metric | `v0.1.0` | `v0.1.1` |
| --- | --- | --- |
| Total scenarios | `10` (`8` failures, `2` expected unknowns) | `10` (`8` failures, `2` expected unknowns) |
| Correct classifications | `9 / 10` (`90.0%`) | `10 / 10` (`100.0%`) |
| False positives | `0 / 2` (`0.0%`) | `0 / 2` (`0.0%`) |
| False negatives | `1 / 8` (`12.5%`) | `0 / 8` (`0.0%`) |

**Honest scope notes:**

- The `10/10` (`100.0%`) result measures the current **10-scenario controlled regression suite**, not arbitrary real-world CI logs.
- Deterministic rules are currently Python-first; non-Python compiler errors (such as TypeScript `TS2322`) fall back to `command_exit_failure` or `unknown`.
- Regex redaction catches common credential formats, not arbitrary high-entropy or encoded secrets.
- Single-user local-only MVP; no auth, no autonomous code editing, no automatic PR creation or deployment.
- **Checks skipped on the verified Windows 11 local environment:** `docker` and `podman` container integration tests (CLIs absent), Windows symlink-escape test (symlink creation unavailable), `semgrep` SAST scan (not installed), and live Ollama smoke test (Ollama service not running).

## Testing and Development

```powershell
# Backend lint, formatting, evaluation baseline, and tests
ruff check .
ruff format --check .
python examples/run_evaluation.py --check
pytest

# Frontend checks (under frontend/)
cd frontend
npm run typecheck
npm test
npm run build
```

Verified `v0.1.1` snapshot: `ruff check .` (`0`), `ruff format --check .` (`0`, `108` files formatted), `pytest` (`0`, `244 passed, 3 skipped`), `examples/run_evaluation.py --check` (`0`), frontend `typecheck` / `vitest` (`4` files, `10` tests) / `vite build` (`0`).

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs `quality` and `frontend` jobs on `ubuntu-24.04` (`permissions: contents: read`, zero required secrets), plus a manual `workflow_dispatch` job `ubuntu-26-compat` (`continue-on-error: true`).

## Repository Structure

```text
.
├── .github/workflows/ci.yml    # GitHub Actions CI (ubuntu-24.04 + manual ubuntu-26-compat)
├── docs/                       # architecture.md, evaluation.md, safety_and_limitations.md, plans/
├── examples/                   # sample_github_actions_failure.log, run_evaluation.py, evaluation_report.json
├── frontend/                   # Optional React 19.3.1 + Vite 8.4.6 + TypeScript + CSS Modules UI
├── investigator/
│   ├── api/                    # Optional FastAPI server, security middleware, plan store
│   ├── persistence/            # SQLite migrations 001-004 and store
│   ├── reasoning/              # Optional loopback-only Ollama adapter & citation gate
│   ├── verification/           # Allowlisted pytest/ruff runner, paths, approval, runtime detection
│   ├── cli.py                  # Primary CLI entrypoint (investigate, list, show, delete, verify)
│   ├── service.py              # Shared report pipeline reused by CLI and API
│   └── *.py                    # Ingestion, redaction, normalization, parsing, evidence, diagnosis, Git, correlation
├── tests/
│   ├── unit/                   # Module, CLI, security, reasoning, persistence, verification unit tests
│   ├── integration/            # SQLite, Git, loopback stub server, FastAPI, container (conditional) tests
│   ├── scenarios/              # Controlled E2E, verification honesty, and evaluation accuracy tests
│   ├── fixtures/               # Sanitized log fixtures and dynamic repository builders
│   └── helpers/                # Temporary Git repository test helper
├── LICENSE                     # MIT License
├── PROGRESS.md                 # Concise factual project handoff log
├── PROJECT_SPEC.md             # Master specification (single source of truth)
└── pyproject.toml              # Single root Python config (version 0.1.1, optional dev/web extras)
```

## Roadmap / Possible Next Steps

- Run real container verification integration tests on a machine with Docker Engine or Podman and a local Python image.
- Run a live Ollama smoke test against a small local model on hardware with sufficient free RAM.
- Expand the evaluation benchmark with diverse real-world, sanitized multi-language CI logs.
- Dispatch and review `ubuntu-26-compat` in GitHub Actions to validate Ubuntu 26.04 compatibility ahead of runner defaults.
- Add optional UI screenshots or a terminal demo GIF once real captures are recorded.

## Documentation and License

- [PROJECT_SPEC.md](PROJECT_SPEC.md) — master specification and decisions log
- [docs/architecture.md](docs/architecture.md) — pipeline architecture, module map, schema evolution, verified tool versions
- [docs/safety_and_limitations.md](docs/safety_and_limitations.md) — threat model, trust boundaries, redaction & SSRF safeguards, gaps
- [docs/evaluation.md](docs/evaluation.md) — deterministic baseline metrics, before/after comparison, and scope notes
- [PROGRESS.md](PROGRESS.md) — factual phase history and verified check log
- [LICENSE](LICENSE) — MIT License, `Copyright (c) 2026 Sohan Kumar Sahu`

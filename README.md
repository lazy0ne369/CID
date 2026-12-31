# CI/CD Failure Investigator

A local-first project for investigating failed CI/CD pipelines with deterministic, evidence-backed analysis. The project scope and all settled decisions are documented in [PROJECT_SPEC.md](PROJECT_SPEC.md). Items marked `OPEN` remain decision gates.

## Local setup

The baseline was prepared on Windows 11 Home Single Language with Python 3.13.12 and Git 2.53.0.windows.2. pytest 9.1.1 was already installed; Ruff 0.17.8 was installed for this baseline. Docker, Podman, and Semgrep were not found on PATH.

Create and activate a virtual environment, then install the pinned development tools:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "pytest==9.1.1" "ruff==0.17.8"
```

Run the baseline checks:

```powershell
ruff check .
pytest
```

The Python project metadata requires exactly Python 3.13.12. No runtime service, credentials, database, or LLM is needed for this repository scaffold.

## CLI input contract (Phase 2)

The CLI reads a log from `--log-file PATH`, or from stdin when that flag is omitted. It accepts optional `--repo-path`, `--job`, `--step`, and `--commit` context. It reads at most `--max-log-bytes + 1` raw bytes (default 5,000,000) to detect oversize input and redacts common credentials before analysis or display. Successful reports use top-level `schema_version: 6` and preserve the unchanged Phase 2 v1 input object under `input`. JSON is written to stdout and a readable summary to stderr. Valid input exits 0; validation errors exit 2.

```powershell
python -m investigator --log-file .\build.log --repo-path . --job tests --step pytest --commit abc123
```

## Git context and correlation (Phase 4)

When `--repo-path` is supplied, the CLI inspects that exact local Git worktree with fixed, read-only Git commands. It collects at most 10 commits by default (`--git-lookback` accepts 1–100), records commit metadata and changed paths without reading diffs, and lists direct workflow files under `.github/workflows/`. Missing or invalid repository context does not discard the log diagnosis. Commit, workflow and failure-path overlaps are reported as hypotheses, never as verified causes. Every Git command has a five-second timeout; commit subjects and paths are redacted before output and persistence.

```powershell
python -m investigator investigate --log-file .\build.log --repo-path . --git-lookback 25
```

## Local report persistence (Phase 5)

Successful investigations are saved in `.investigator/investigations.db` by default. Use `--db-path PATH` to select another SQLite file or `--no-persist` for a stateless run. The CLI also supports `list`, `show INVESTIGATION_ID`, and `delete INVESTIGATION_ID`; deletion is explicit and manual. Phase 5 records verification as `not_run` and does not execute project commands.

```powershell
python -m investigator investigate --log-file .\build.log
python -m investigator list
python -m investigator show <investigation-id>
python -m investigator delete <investigation-id>
```

## Explicit verification (Phase 6)

Verification is never run during `investigate`. `verify` prints the selected allowlisted profile and safety limits before requiring an interactive `y` or explicit `--approve-execution`. Container mode requires an already installed Docker or Podman runtime and an already local image passed with `--image`; it never pulls an image. Host execution requires both `--allow-host-execution` and approval.

```powershell
python -m investigator verify <investigation-id> --check-id pytest --image local/python-checks:latest
python -m investigator verify <investigation-id> --check-id ruff --allow-host-execution --approve-execution
```

## Optional local model reasoning (Phase 7)

Local Ollama reasoning is strictly optional and **disabled by default**. Core deterministic investigation, tests, and persistence work with zero model installed or running. Use Python stdlib HTTP/JSON only; no new runtime dependencies, paid APIs, or remote inference providers are permitted.

Enable explicitly with `--enable-local-model` and a local model name (`--ollama-model` or optional `OLLAMA_MODEL`; no model name is hardcoded). The endpoint defaults to `http://127.0.0.1:11434` (`--ollama-url` or optional `OLLAMA_BASE_URL`) and enforces a strict loopback allowlist (`localhost`, `127.0.0.1`, `::1`), blocks embedded credentials, disables proxy env vars and HTTP redirects, caps context at 12,000 characters (`context_truncated`), caps responses at 256 KB, defaults timeout to 30 seconds (`--ollama-timeout` `1–120`, zero retries), validates every cited `evidence_id`, redacts all model-returned text, and never alters `diagnosis_status` or `verification_status`.

```powershell
python -m investigator investigate --log-file .\build.log --enable-local-model --ollama-model qwen2:0.5b
```

## Optional local web UI and FastAPI backend (Phase 8)

The CLI remains the primary scriptable interface and requires zero web dependencies. Optional FastAPI + React web UI dependencies are listed under the `web` extra in `pyproject.toml` (`pip install ".[web]"`).

Start the loopback-only API server (`127.0.0.1:8000` by default; never binds `0.0.0.0`):

```powershell
python -m investigator.api.server --port 8000
```

Add `--enable-http-host-execution` only when intentionally permitting `host_opt_in` verification runs over local HTTP. Pass `--static-dir frontend/dist` to serve the built React app from the same origin.

For frontend development (Vite `8.x`, React `19.3.x`, TypeScript, CSS Modules):

```powershell
cd frontend
npm install
npm run dev
npm run typecheck
npm test
npm run build
```

## Architecture direction

The implemented workflow accepts pipeline logs and optional repository context, normalizes input, parses failures, performs deterministic diagnosis, correlates evidence, optionally adds loopback-only cited local-model hypotheses, and reports recommendations separately from verification. SQLite persistence (`001`–`004` migrations) and the explicit allowlisted verification runner are implemented. Git inspection is local and read-only.

## Zero-cost reproducible demo (Phase 9)

Run the sanitized sample log through the CLI (no database required with `--no-persist`, no web deps, no LLM required):

```powershell
python -m investigator investigate --log-file .\examples\sample_github_actions_failure.log --no-persist
```

Run the standalone deterministic classification evaluation and verify the committed report:

```powershell
python examples/run_evaluation.py --check
```

## Documentation

- [Architecture overview](docs/architecture.md) — logical flow, module map, schema `v1`–`v6`, migrations `001`–`004`, verified tool versions
- [Safety boundaries & honest limitations](docs/safety_and_limitations.md) — threat model, redaction limits, SSRF/loopback checks, command allowlisting
- [Classification evaluation](docs/evaluation.md) — exact scenario counts/rates including measured false negative & Python-first limits

## Release & demo checklist

- [x] Deterministic CLI runs offline with zero paid APIs, zero web deps, and zero LLM required
- [x] Report schema v6 with forward-only SQLite migrations `001`–`004`
- [x] Optional loopback-only Ollama adapter with citation gate and deterministic fallback
- [x] Optional local-only FastAPI backend (`web` extra) and React/Vite/TypeScript UI (`frontend/`)
- [x] Controlled E2E scenario suite, verification honesty tests, and reproducible evaluation report
- [x] CI pinned to `ubuntu-24.04` (free public-repo runner, `contents: read`, no secrets required)
- [ ] Container runtime integration tests (pending local Docker or Podman installation)
- [ ] Static SAST scan (pending local Semgrep installation)
- [ ] Live Ollama smoke test (pending running Ollama + pulled small model)
- [ ] Repository `LICENSE` (`OPEN` in `PROJECT_SPEC.md` #22) and release tag (`OPEN` in `PROJECT_SPEC.md` #23)

## Continuous integration

The GitHub Actions workflow runs Ruff, pytest, and frontend typecheck/Vitest/build checks on standard `ubuntu-24.04` runners (`contents: read`, zero required secrets). An optional manual `workflow_dispatch` job tests `ubuntu-26.04` compatibility (`continue-on-error: true`). Public-repository standard runner usage is the intended free CI path; private-repository allowances depend on GitHub's plan.

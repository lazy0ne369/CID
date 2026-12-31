# Safety Boundaries, Threat Model & Honest Limitations

## Core Trust Principle

Every external input — **pipeline logs, repository files, commit messages, file paths, HTTP request payloads, and local-model outputs** — is treated as **untrusted data**. Untrusted content must never execute commands, supply approval flags, bypass path validation, or alter verification/diagnosis status.

## Security Controls Implemented

1. **Secret Redaction (`investigator/redaction.py`)**
   - Deterministic regexes replace GitHub PATs, AWS access/secret keys, Bearer/Authorization headers, generic `password=`/`secret=`/`token=` assignments, and multiline private-key blocks with `[REDACTED:<type>]`.
   - Redaction runs before analysis, display, persistence, outbound Ollama prompts, and API serialization. Multiline private keys preserve exact newline counts so line numbers stay stable.
   - Verified in `tests/scenarios/test_e2e_scenarios.py::test_synthetic_secrets_redacted_in_cli_sqlite_and_api` across CLI stdout/stderr, raw SQLite database bytes, and FastAPI JSON.
2. **Input & Resource Bounds**
   - Raw log input capped at `5,000,000` bytes by default (`413 log_too_large` over HTTP, exit `2` on CLI). Never silently truncated.
   - Local Ollama context capped at `12,000` characters (explicit `context_truncated: true`); responses capped at `256 KB` (`262,144` bytes).
   - Verification stdout/stderr capped at `1,000,000` bytes per stream.
3. **Command Allowlisting & Verification Isolation (`investigator/verification/`)**
   - Only fixed `pytest` and `ruff` profiles assembled as argv arrays with `shell=False`. No arbitrary command strings, shell metacharacters, deploy, push, or package-install commands.
   - Target paths validated against traversal and resolved strictly inside the workspace root.
   - Container mode is the default and **fails closed** (`inconclusive` / `container_runtime_unavailable`) if Docker/Podman is absent. Container argv enforces `--network=none`, `--read-only`, read-only workspace mount, bounded `/tmp`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `512m` memory, `1.0` CPU, `128` PIDs, and non-root UID.
   - Host execution requires explicit `--allow-host-execution` (CLI) or `--enable-http-host-execution` (HTTP server).
   - HTTP verification uses a two-step dry-run plan returning a single-use SHA-256 `plan_hash` + `plan_id` expiring in 5 minutes; replayed, expired, or mismatched plans return `409`.
4. **Read-Only Git Inspection (`investigator/repository.py`)**
   - Fixed read-only Git commands with `shell=False`, 5-second timeout per command, pager/hooks/fsmonitor/external diff/textconv disabled, option terminator (`--`), and strict SHA validation. Never reads full diffs or executes repo code.
5. **Loopback-Only Boundaries & Prompt-Injection Defense**
   - **Ollama (`investigator/reasoning/`):** Disabled by default. Accepts only `http`/`https` to exact allowlist (`localhost`, `127.0.0.1`, `::1`), checks resolved IPs are loopback, blocks embedded credentials, ignores HTTP proxy env vars (`ProxyHandler({})`), and disables redirects. System prompt frames all log/commit/path content as untrusted quoted data. Citation gate drops fabricated `evidence_ids` and rejects outputs with zero valid citations.
   - **FastAPI (`investigator/api/`):** Strictly binds `127.0.0.1` by default (rejects `0.0.0.0`). Strict CORS allowlist (`http://127.0.0.1:5173`, `http://localhost:5173`, `allow_credentials=False`). Mutating endpoints validate `Origin`, require `Content-Type: application/json`, and require `X-CID-Client: local-ui`. Unhandled `500` responses omit stack traces and exception messages.
6. **Zero-Cost Guarantee**
   - No paid LLM APIs, hosted databases, cloud deployments, Redis, or PostHog. Core CLI requires zero web or ML runtime dependencies.

## Honest Limitations & Known Gaps

- **Python-first rules:** Deterministic failure classification currently targets Python (`pip`, `ModuleNotFoundError`/`ImportError`, `SyntaxError`/`IndentationError`/`Traceback`, `pytest`). Non-Python compiler/build errors (e.g., TypeScript `TS2322`) fall back to `command_exit_failure` or `unknown`.
- **Single-line HTTP/network install matching:** As documented in [evaluation.md](evaluation.md), `pip` network errors that do not include the literal word `pip` or `install` on the same line as `HTTP`/`network` (e.g., `Could not fetch URL ... HTTP 503`) currently return `unknown` (`INV-UNKNOWN-001`) instead of `dependency_install_failure`.
- **Regex redaction boundaries:** Regexes catch common token/header/assignment/key formats but cannot guarantee detection of arbitrary high-entropy secrets, custom formats, or encoded/split credentials.
- **Correlation is not causation:** Git correlations (`dep_manifest_change`, `failing_file_change`, `workflow_config_change`, `recent_commit_context`) are deterministic hypotheses only.
- **Single-user local MVP:** No authentication or multi-user access control is implemented; do not expose the FastAPI server beyond loopback.
- **Environment gaps on the verified dev machine:**
  - `docker` and `podman` are not installed → real container execution tests skip explicitly.
  - `semgrep` is not installed → static SAST scan skipped.
  - Windows symlink creation is unavailable → symlink-escape unit test skips explicitly.
  - Ollama is not running (and available RAM was ~2.23 GiB free, CPU-only) → live model smoke test skipped; mocked/stub-server tests verify fallback and schema validation.
- **In-memory verification plan store:** Single-use HTTP verification plans live in memory inside the local API process (restarting the server invalidates unconsumed plans).
- **Out of scope:** Autonomous code editing, automatic PR creation/deployment, GitHub API/webhook ingestion, multi-tenant auth, and hosted cloud deployments.

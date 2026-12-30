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

The CLI reads a log from `--log-file PATH`, or from stdin when that flag is omitted. It accepts optional `--repo-path`, `--job`, `--step`, and `--commit` context. It reads at most `--max-log-bytes + 1` raw bytes (default 5,000,000) to detect oversize input and redacts common credentials before analysis or display. Success JSON has top-level `schema_version: 1`, the unchanged Phase 2 input object under `input`, and normalized log, step, finding, evidence, and deterministic diagnosis fields. `--context-lines` controls evidence context (default 2). JSON is written to stdout and a readable input/diagnosis summary to stderr. Valid input exits 0; validation errors exit 2. The repository path is captured only; Git inspection and repository correlation are deferred.

```powershell
python -m investigator --log-file .\build.log --repo-path . --job tests --step pytest --commit abc123
```

## Architecture direction

The intended workflow accepts pipeline logs and optional repository context, normalizes input, parses failures, performs deterministic diagnosis, correlates evidence, and reports recommendations separately from verification. SQLite remains the selected local persistence technology; Ollama is optional and deferred. Phase 3 will define the first failure taxonomy, diagnosis ranking, and GitHub Actions step-parsing scope.

## Continuous integration

The GitHub Actions workflow runs Ruff and pytest on a standard Ubuntu runner with Python 3.13.12. Public-repository standard runner usage is the intended free CI path; private-repository allowances depend on GitHub's plan.

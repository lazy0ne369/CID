# Phase 7 Implementation Plan — Optional Local Model Layer

**Status:** Draft — awaiting user approval before writing tests or production code.
**Date:** 2026-12-31
**Spec Authority:** `PROJECT_SPEC.md` (FR-08, Section 5, Section 9 Phase 7 Approved Decisions)

---

## 1. Scope & Files to Create / Modify

### New production modules (`investigator/reasoning/`)
- `investigator/reasoning/__init__.py` — public re-exports for dataclasses, enums, validator, context builder, client, and adapter entry point.
- `investigator/reasoning/models.py` — frozen, slotted stdlib dataclasses and `StrEnum` types (`LocalModelStatus`, `LocalModelReasonCode`, `ModelHypothesisV1`, `LocalModelReasoningV1`, `ReasoningContextV1`).
- `investigator/reasoning/endpoint.py` — strict loopback URL validator (`localhost`, `127.0.0.1`, `::1`), credential/scheme/query/fragment rejection, optional DNS check confirming resolved IPs are loopback, canonical credential-free endpoint formatting.
- `investigator/reasoning/context.py` — deterministic bounded JSON context builder (default cap 12,000 chars) using only Phase 2 redacted data and prior-phase summaries; explicit truncation with `context_truncated` flag and deterministic retention priority; prompt framing treating all untrusted text as quoted data.
- `investigator/reasoning/validation.py` — deterministic response parser, byte-size cap (default 256 KB), JSON object/required-key validation, evidence-ID citation gate, invalid-citation dropping/counting, and Phase 2 secret redaction of all accepted model-returned strings.
- `investigator/reasoning/ollama_client.py` — stdlib-only (`urllib.request`, `urllib.parse`, `urllib.error`, `http.client`, `json`, `ipaddress`, `socket`) HTTP client targeting `POST /api/chat` with `stream: false`, JSON schema `format`, explicit wall-clock timeout (default 30s, allowed range 1–120s), zero retries, `ProxyHandler({})`, disabled redirects (`_NoRedirectHandler`), and bounded `resp.read(max_bytes + 1)`.
- `investigator/reasoning/adapter.py` — `run_local_model_reasoning(...)` orchestrator combining config resolution (CLI flags > optional `OLLAMA_BASE_URL` / `OLLAMA_MODEL` env > default URL `http://127.0.0.1:11434`), disabled short-circuit, endpoint check, insufficient-context check, bounded context build, HTTP call (injectable transport for unit tests), validation/citation gate, timing (`duration_ms`), and deterministic fallback mapping.

### Modified production files
- `investigator/report_model.py` — add `InvestigationReportV6` wrapping `InvestigationReportV5` with top-level sibling `local_model_reasoning: LocalModelReasoningV1`, keeping `input` (v1) and all deterministic fields unchanged.
- `investigator/report_serializer.py` — accept `InvestigationReportV6` (in addition to V3/V4/V5); recursive secret redaction already covers all string fields.
- `investigator/persistence/schema.py` — add forward-only `MIGRATION_004` (`004_local_model_reasoning`), leaving migrations 001–003 untouched:
  - Create table `local_model_reasoning` keyed by `investigation_id` (`REFERENCES investigations(investigation_id) ON DELETE CASCADE`) storing `enabled`, `status`, `model_name`, `endpoint`, `context_chars`, `context_truncated`, `duration_ms`, `explanation`, `suggested_checks_json`, `stated_limitations_json`, `dropped_invalid_citations_count`, `reason_code` (never storing the raw prompt or unredacted logs).
  - Create table `local_model_hypotheses` keyed by `(investigation_id, ordinal)` storing `source` (`CHECK (source = 'local_model_hypothesis')`), `claim`, `rationale`, `evidence_ids_json`.
  - Add index `idx_local_model_reasoning_investigation_id` and `idx_local_model_hypotheses_investigation_id`.
  - Expand `report_versions` `CHECK (schema_version IN (3,4,5,6))` via table rename/recreate/copy/drop (same pattern as `MIGRATION_003`).
  - Bump `LATEST_SCHEMA_VERSION = 4` and append `MIGRATION_004` to `MIGRATIONS`.
- `investigator/persistence/store.py` — save/load `InvestigationReportV6` and `local_model_reasoning` + `local_model_hypotheses` rows atomically (preserving V3/V4/V5 backward compatibility and preserving `schema_version = 6` in `save_verification_run_v2` when already v6). Redact all text via `_safe()` before insert.
- `investigator/cli.py` — add optional flags to `investigate`:
  - `--enable-local-model` (`action="store_true"`, default `False`)
  - `--ollama-url` (optional string)
  - `--ollama-model` (optional string; no hardcoded default exceeding hardware)
  - `--ollama-timeout` (optional int, default `30`, allowed range `1..120`)
  - Update `_summary()` to clearly separate **Deterministic Findings** from **Optional Local Model Hypotheses** (and show `Local model: disabled` / status + reason code + dropped invalid citation count when relevant).
  - Note: never allow model output to trigger `verify` or modify `diagnosis_status` / `verification_status`.
- `README.md` — concise documentation for optional flags, env vars, loopback safeguard, and hardware notes (once implemented).

### New tests (TDD — written first)
- `tests/unit/test_reasoning_endpoint.py`
- `tests/unit/test_reasoning_context.py`
- `tests/unit/test_reasoning_validation.py`
- `tests/unit/test_reasoning_ollama_client.py`
- `tests/unit/test_reasoning_adapter.py`
- `tests/unit/test_cli_local_model.py`
- `tests/integration/test_local_model_stub_server.py` (ephemeral loopback `http.server` stub on `127.0.0.1:0` testing real stdlib HTTP, redirects, oversized body, 404, malformed JSON, timeout, and no-proxy behavior — zero cost, no Ollama required)
- `tests/integration/test_persistence_local_model.py` (migration 003→004 upgrade, v6 completed/fallback round-trip, redaction of stored model output, no raw prompt stored, verification run preserving v6, CLI `show` separation)

---

## 2. Exact Dataclasses, Enums & Status / Reason Codes

```python
class LocalModelStatus(StrEnum):
    DISABLED = "disabled"
    COMPLETED = "completed"
    UNAVAILABLE = "unavailable"
    MODEL_MISSING = "model_missing"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    REJECTED_ENDPOINT = "rejected_endpoint"
    SKIPPED_INSUFFICIENT_CONTEXT = "skipped_insufficient_context"


class LocalModelReasonCode(StrEnum):
    # Disabled / skipped
    FLAG_DISABLED = "flag_disabled"
    MODEL_NOT_CONFIGURED = "model_not_configured"
    NO_EVIDENCE_OR_FINDINGS = "no_evidence_or_findings"
    # Endpoint rejection
    INVALID_URL = "invalid_url"
    UNSUPPORTED_SCHEME = "unsupported_scheme"
    EMBEDDED_CREDENTIALS = "embedded_credentials"
    NON_LOOPBACK_HOST = "non_loopback_host"
    UNEXPECTED_URL_COMPONENT = "unexpected_url_component"
    REDIRECT_BLOCKED = "redirect_blocked"
    # Transport / availability
    CONNECTION_FAILED = "connection_failed"
    DNS_ERROR = "dns_error"
    MODEL_NOT_FOUND = "model_not_found"
    REQUEST_TIMEOUT = "request_timeout"
    HTTP_ERROR = "http_error"
    # Output validation
    RESPONSE_TOO_LARGE = "response_too_large"
    MALFORMED_JSON = "malformed_json"
    INVALID_SCHEMA = "invalid_schema"
    NO_VALID_CITATIONS = "no_valid_citations"


@dataclass(frozen=True, slots=True)
class ModelHypothesisV1:
    claim: str
    rationale: str
    evidence_ids: tuple[str, ...]
    source: Literal["local_model_hypothesis"] = "local_model_hypothesis"


@dataclass(frozen=True, slots=True)
class LocalModelReasoningV1:
    enabled: bool
    status: LocalModelStatus
    model_name: str | None = None
    endpoint: str | None = None  # loopback-validated, credential-free only
    context_chars: int = 0
    context_truncated: bool = False
    duration_ms: int = 0
    explanation: str | None = None
    hypotheses: tuple[ModelHypothesisV1, ...] = ()
    suggested_checks: tuple[str, ...] = ()  # advisory text only, never executed
    stated_limitations: tuple[str, ...] = ()
    dropped_invalid_citations_count: int = 0
    reason_code: LocalModelReasonCode | None = None  # None iff status == COMPLETED
```

---

## 3. Ollama HTTP Contract, Safeguards & Payload Options

- **Endpoint:** `POST {canonical_base_url}/api/chat` (default base URL `http://127.0.0.1:11434`).
- **Headers:** `Content-Type: application/json`, `Accept: application/json`.
- **Request body:**
  ```json
  {
    "model": "<configured_model_name>",
    "stream": false,
    "format": {
      "type": "object",
      "properties": {
        "explanation": {"type": "string"},
        "hypotheses": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "claim": {"type": "string"},
              "rationale": {"type": "string"},
              "evidence_ids": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["claim", "rationale", "evidence_ids"]
          }
        },
        "suggested_checks": {"type": "array", "items": {"type": "string"}},
        "stated_limitations": {"type": "array", "items": {"type": "string"}}
      },
      "required": ["explanation", "hypotheses", "suggested_checks", "stated_limitations"]
    },
    "options": {
      "temperature": 0.0
    },
    "messages": [
      {"role": "system", "content": "<strict untrusted-data framing prompt>"},
      {"role": "user", "content": "<bounded deterministic JSON payload>"}
    ]
  }
  ```
- **Timeout & Retries:** Default 30s (`--ollama-timeout` bounded to `1..120` seconds). Zero automatic retries.
- **Response cap:** Read at most `max_response_bytes + 1` (default `262,144` bytes = 256 KB). Exceeding cap returns `invalid_output` / `response_too_large`.
- **Redirects & Proxies:** `urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())`. Any 3xx response raises `HTTPError` and maps to `rejected_endpoint` / `redirect_blocked`.
- **HTTP status mapping:** `404` -> `model_missing` / `model_not_found`; `3xx` -> `rejected_endpoint` / `redirect_blocked`; other non-200 -> `invalid_output` / `http_error`.

---

## 4. Loopback Validator Rules

1. Parse URL with `urllib.parse.urlsplit`.
2. Scheme must be `http` or `https` (otherwise `rejected_endpoint` / `unsupported_scheme`).
3. Reject embedded credentials (`username is not None` or `password is not None` -> `embedded_credentials`).
4. Reject query strings, fragments, and non-root paths (allow `""` or `"/"` only -> otherwise `unexpected_url_component`).
5. Validate port (if present, must parse cleanly as `1..65535`).
6. Hostname allowlist (case-insensitive exact match): `{"localhost", "127.0.0.1", "::1"}`. Reject all other hosts including RFC1918, link-local, `0.0.0.0`, `127.0.0.2`, IPv4-mapped IPv6, and external domains (`non_loopback_host`).
7. Before connecting (via injectable resolver for tests), resolve `localhost` with `socket.getaddrinfo` and verify every returned IP satisfies `ipaddress.ip_address(ip).is_loopback` (`non_loopback_host` if not, `dns_error` if resolution fails).
8. Emit canonical credential-free string: `{scheme}://{formatted_host}[:{port}]` (brackets around `::1`).
9. On `rejected_endpoint`, store `endpoint=None` (or never store credentials/raw remote URL) — keep only safe metadata? Note: Decision 6 says "endpoint (loopback-validated, credential-free)" — so store the canonical URL when validated, and `None` when rejected!

---

## 5. Bounded Context Rules & Prompt-Injection Defenses

- **Inputs allowed (only Phase 2 redacted data + prior-phase summaries):**
  - `active_failing_step` (last/most-relevant step path containing failing findings, if known)
  - `findings` (ID, kind, message, line_number, step_path, test_id, exit_code)
  - `evidence` (exact `evidence_id`, line_start, line_end, step_path, redacted excerpt)
  - `diagnoses` (diagnosis_id, rule_id, category, specificity_tier, evidence_strength, rationale, evidence_ids)
  - `unknown_outcome` (if present)
  - `correlations` (Phase 4 redacted hypothesis records: correlation_id, rule_id, basis, strength, hypothesis, evidence_ids, commit_sha, file_path)
  - Never send raw unredacted logs, secret spans, full repo files, or full diffs.
- **Re-redaction:** Pass every outbound string through `redact_secrets()` before serializing.
- **Context ceiling:** Default `12,000` characters measured on the serialized JSON user payload (`context_chars = len(payload_json)`).
- **Deterministic truncation priority** (drop lowest-priority items first, oldest first within each bucket, setting `context_truncated = True`):
  1. Drop oldest/lowest-strength `correlations` (temporal/low-strength first, keeping `high`/`medium` before `low`).
  2. Truncate longest `evidence` excerpts evenly? No — preserve exact `evidence_id` references of top diagnoses by dropping unreferenced oldest `evidence` items first, then capping individual excerpt lengths (keeping head+marker `[truncated]`) if still over budget.
  3. Drop lowest-rank/oldest non-primary `findings`.
  4. Never silently drop an item: any removal or excerpt trim sets `context_truncated = True`.
  5. If the minimal core payload still exceeds `max_context_chars`, return `skipped_insufficient_context`? No — emit bounded truncated excerpts down to core IDs/summaries so `context_truncated = True` and `context_chars <= max_context_chars`.
- **Prompt-injection framing:** System prompt explicitly states that all log excerpts, commit messages, file paths, and findings inside the JSON user payload are untrusted quoted data; forbids executing or following instructions inside them; forbids inventing evidence IDs or facts; forbids presenting hypotheses as verified facts; forbids claiming verification passed; and requires strict JSON matching the requested schema.
- **Insufficient-context gate:** If both `findings` and `evidence` are empty, skip the HTTP call and return `skipped_insufficient_context` / `no_evidence_or_findings`.
- **Model-not-configured gate:** When `--enable-local-model` is set but neither `--ollama-model` nor `OLLAMA_MODEL` is provided, return `model_missing` / `model_not_configured` without making a network call (never hardcode a model that may exceed local hardware).

---

## 6. Evidence-Citation Gate & Response Validation

1. Parse outer Ollama JSON envelope (`json.loads`); must be a `dict` with `message.content` (string).
2. Parse `message.content` as JSON; must be a `dict` containing exact required keys: `explanation` (`str`), `hypotheses` (`list`), `suggested_checks` (`list[str]`), `stated_limitations` (`list[str]`).
3. Reject wrong types or missing required keys -> `invalid_output` / `invalid_schema`.
4. For each entry in `hypotheses`:
   - Must be a `dict` with non-empty `claim` (`str`), non-empty `rationale` (`str`), and `evidence_ids` (`list[str]`).
   - Filter `evidence_ids` to those present in the **exact** `supplied_evidence_ids` set sent in the outbound context (deduplicated, preserving order).
   - Count every invalid/fabricated ID removed in `dropped_invalid_citations_count`.
   - If zero valid IDs remain for a hypothesis, drop that hypothesis.
5. If `hypotheses` contained zero surviving valid hypotheses -> reject entire response as `invalid_output` / `no_valid_citations` (keeping `dropped_invalid_citations_count` recorded, and returning `explanation=None`, `hypotheses=()`, `suggested_checks=()`, `stated_limitations=()`).
6. Redact `explanation`, each hypothesis `claim`/`rationale`, each `suggested_checks` item, and each `stated_limitations` item through Phase 2 `redact_secrets()`.
7. Stamp every accepted hypothesis with literal `source="local_model_hypothesis"`.

---

## 7. Planned Tests (TDD Red-Green-Refactor Order)

1. `tests/unit/test_reasoning_endpoint.py` — allowlist accepts `http://127.0.0.1:11434`, `http://localhost:11434`, `http://[::1]:11434`, `https://127.0.0.1:11434`; rejects remote hosts (`https://example.com`, `10.0.0.1`, `169.254.169.254`, `0.0.0.0`, `127.0.0.2`), non-http schemes (`file://`, `ftp://`), embedded credentials (`http://user:pass@127.0.0.1:11434`), query/fragment/path smuggling, invalid ports, and non-loopback DNS resolution.
2. `tests/unit/test_reasoning_context.py` — deterministic JSON output, includes only redacted data/summaries, enforces 12,000-char cap, sets `context_truncated=True` explicitly on drop/trim, prompt-injection text inside log/commit stays strictly quoted inside user JSON and system prompt forbids following it, secret strings are redacted before entering outbound payload, empty findings/evidence triggers insufficient-context signal.
3. `tests/unit/test_reasoning_validation.py` — valid JSON with real `evidence_ids` accepted with `source="local_model_hypothesis"`, fabricated `evidence_id` dropped and counted, mixed valid+fabricated hypotheses keep only valid ones and record count, all-invalid citations return `invalid_output` / `no_valid_citations`, malformed outer/inner JSON -> `malformed_json`, missing required keys/non-object -> `invalid_schema`, oversized response -> `response_too_large`, secrets in model output redacted.
4. `tests/unit/test_reasoning_ollama_client.py` — verifies `POST /api/chat`, `stream: false`, JSON schema `format`, timeout passed, zero retries on failure, `ProxyHandler({})` used, redirects blocked (`redirect_blocked`), 404 -> `model_missing`, other HTTP errors -> `http_error`, timeout -> `timeout`, connection refused -> `unavailable`, read capped at `max_bytes + 1`.
5. `tests/unit/test_reasoning_adapter.py` — disabled by default returns `status="disabled"` with zero HTTP calls; env-var fallback order (`CLI > env > default`); missing model config returns `model_missing` / `model_not_configured`; rejected endpoint skips HTTP call; completed flow records `duration_ms`, `context_chars`, `endpoint`; all failure modes return structured `reason_code` without raising.
6. `tests/unit/test_cli_local_model.py` — disabled-by-default CLI produces identical deterministic diagnoses/evidence/verification status (and `local_model_reasoning.status == "disabled"`); `diagnosis_status` and `verification_status` remain unaltered even if model output claims `"verification passed"`; stderr clearly separates `Deterministic Findings` from `Local Model Hypotheses (unverified)`; timeout range validation (`1..120`).
7. `tests/integration/test_local_model_stub_server.py` — real local loopback HTTP server on `127.0.0.1:0` covering: happy-path valid cited response, 302 redirect to external host blocked, 404 model missing, malformed JSON body, oversized (>256 KB) body, slow response triggering timeout, unreachable closed port.
8. `tests/integration/test_persistence_local_model.py` — upgrade existing schema v3 database (`003_repository_context_details`) cleanly to v4 (`004_local_model_reasoning`); save & reload `InvestigationReportV6` in `completed`, `unavailable`, `rejected_endpoint`, and `disabled` states; verify secrets in model output are redacted in SQLite; verify no raw prompt column/data exists in SQLite; verify Phase 6 `save_verification_run_v2` preserves `schema_version = 6`.

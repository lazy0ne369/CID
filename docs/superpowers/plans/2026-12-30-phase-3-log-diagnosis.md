# Phase 3 Log Parsing and Deterministic Diagnosis Plan

> **For agentic workers:** Use native red-green-refactor TDD in this workspace. The user must approve this plan and the CLI output-envelope choice before production code is written.

**Goal:** Parse normalized CI logs into step-aware evidence and deterministic, ranked v1 diagnoses.

**Architecture:** Keep Phase 2 input unchanged. Build aligned display/matching views, parse GitHub Actions step context and observed findings, extract bounded evidence excerpts, and apply an explainable stdlib rule catalogue. No command from a log is executed.

**Tech Stack:** Python 3.13.12 stdlib (`dataclasses`, `re`, `json`), pytest 9.1.1, Ruff 0.17.8.

**Spec:** `PROJECT_SPEC.md`, FR-02/FR-03, Phase 3 Approved Decisions, and Phase 3 roadmap.
**Approved output contract:** successful JSON has top-level `schema_version: 1`; the unchanged Phase 2 v1 object is nested under `input`.

## Global Constraints

- Keep runtime dependencies at stdlib only and preserve deterministic operation.
- Keep every input line; normalize CRLF/CR to LF and strip ANSI only in the matching view.
- Keep evidence line numbers aligned with Phase 2 redacted text.
- Fixtures contain synthetic data only. Never execute log content.
- Observations, evidence, diagnoses, recommendations, and verification status stay distinct.
- Leave repository inspection, persistence, verification, API routes, and Phase 4 correlation out of scope.

## Review Focus

- Timestamped ANSI/CRLF input must retain line alignment between display and matching views: test normalization and evidence ranges.
- Nested/unclosed/malformed group markers must preserve all lines and use unknown step context when unavailable: test step parsing.
- A root-cause signal beside pytest failure and process exit must outrank symptoms deterministically: test diagnosis order.
- Dependency-install tracebacks must not be mislabeled as Python runtime failures: test overlapping root-cause signals.
- Empty, truncated, and unrecognized logs must produce explicit unknown/empty parser outcomes without invented causes: test parser fallback cases.

## Proposed Dataclass Schemas

All records are frozen, slotted stdlib dataclasses. Enums are `StrEnum` values serialized as their lowercase string values.

```python
@dataclass(frozen=True, slots=True)
class NormalizedLogV1:
    display_text: str  # line endings are LF; ANSI remains; text is Phase 2 redacted
    matching_text: str  # same line structure; ANSI removed
    line_count: int


@dataclass(frozen=True, slots=True)
class StepSpanV1:
    step_path: tuple[str, ...]  # nested group names from outer to inner
    start_line: int  # one-based, inclusive
    end_line: int  # one-based, inclusive; EOF for unclosed group
    closed: bool


@dataclass(frozen=True, slots=True)
class ExtractedFindingV1:
    finding_id: str  # stable within one parse, e.g. F0001
    kind: FindingKind
    message: str  # excerpt text from matching view; no raw secret
    line_number: int  # one-based in display_text
    step_path: tuple[str, ...] | None
    test_id: str | None = None
    exit_code: int | None = None


@dataclass(frozen=True, slots=True)
class EvidenceItemV1:
    evidence_id: str  # stable within one report, e.g. E0001
    line_start: int  # one-based, inclusive
    line_end: int  # one-based, inclusive
    step_path: tuple[str, ...] | None
    excerpt: str  # sanitized display_text, ANSI retained
    finding_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DiagnosisResultV1:
    rule_id: str
    category: FailureCategory
    specificity_tier: SpecificityTier
    evidence_strength: EvidenceStrength
    rationale: str
    evidence_ids: tuple[str, ...]
    recommended_next_action: str


@dataclass(frozen=True, slots=True)
class UnknownOutcomeV1:
    rule_id: str  # INV-UNKNOWN-001
    category: FailureCategory  # unknown
    rationale: str  # explicit insufficient-evidence explanation
    evidence_ids: tuple[str, ...]
    evidence_strength: EvidenceStrength  # low
    recommended_next_action: str


@dataclass(frozen=True, slots=True)
class DiagnosisReportV1:
    diagnoses: tuple[DiagnosisResultV1, ...]
    unknown_outcome: UnknownOutcomeV1 | None
```

`FindingKind`, `FailureCategory`, `SpecificityTier`, and `EvidenceStrength` live in `investigator/result_model.py`. `normalize_log(input: InvestigationInputV1) -> NormalizedLogV1`; `parse_steps(log: NormalizedLogV1) -> tuple[StepSpanV1, ...]`; `extract_findings(log, steps) -> tuple[ExtractedFindingV1, ...]`; `collect_evidence(log, findings, steps, context_lines=2) -> tuple[EvidenceItemV1, ...]`; `diagnose(findings, evidence) -> DiagnosisReportV1`.

The proposed group parser uses a stack. A nested step path includes each active group. An unclosed group spans through EOF with `closed=False`. An unmatched end marker gets no step context and does not discard lines. Marker-free logs have no step spans; findings/evidence use `step_path=None`. Evidence excerpts use two preceding and two following lines by default, clamped at log boundaries; the CLI exposes `--context-lines` for a non-negative override.

## Proposed Rule Catalogue

Specificity tiers sort as root cause (0), test symptom (1), generic exit symptom (2). Within a tier, sort high, medium, low evidence strength, then stable catalogue order. The strength assignments below are proposals for approval.

| `rule_id` | Category | Match criteria | Tier | Evidence strength | Recommended next action |
|---|---|---|---:|---|---|
| `INV-MISSING-DEPENDENCY-001` | `missing_dependency` | `ModuleNotFoundError`, import failure naming a module, or `No module named ...` outside a pip-install failure block | 0 | High for explicit exception; medium for text-only phrase | Check dependency declaration and the failing job's install step. |
| `INV-PIP-INSTALL-001` | `dependency_install_failure` | pip resolver `ResolutionImpossible`, `No matching distribution found`, wheel/build-backend failure, or install-time network/HTTP error | 0 | High for resolver/build errors; medium for network/HTTP | Check constraints, package metadata/build requirements, and registry availability. |
| `INV-PYTHON-RUNTIME-001` | `syntax_or_runtime_error` | `SyntaxError`, `IndentationError`, or unhandled Python traceback outside dependency installation | 0 | High for syntax exceptions; medium for other traceback endings | Inspect the cited traceback location and reproduce the failing test/check. |
| `INV-PYTEST-FAILURE-001` | `test_failure` | pytest failed test ID, `FAILED`/`ERRORS` summary, collection error, or `AssertionError` | 1 | High for pytest summary/collection; medium for standalone assertion | Inspect the failed test and its nearby sanitized evidence. |
| `INV-COMMAND-EXIT-001` | `command_exit_failure` | Non-zero exit code or `Process completed with exit code N`, only if no more-specific rule matches that failure | 2 | Low as a cause; exit code remains an observed fact | Inspect the preceding step output; do not execute the logged command. |
| `INV-UNKNOWN-001` | `unknown` | No diagnosis rule matches sufficient evidence | — | Low | Request the complete failing-step log and relevant job metadata. |

Each matched diagnosis links only evidence IDs that support its rationale. The report retains all observed findings even when a higher-specificity rule ranks first. No floating-point confidence values are emitted.

## Approved Output Envelope

Successful output uses `schema_version: 1` at the top level and nests
the unchanged Phase 2 input object under `input`. The report fields are
`normalized_log`, `steps`, `findings`, `evidence`, `diagnoses`, and
nullable `unknown_outcome`. The nested `input.schema_version` remains
the Phase 2 contract's value. Validation-error output remains unchanged.

## Exact Files

**Create:**
- `investigator/result_model.py`
- `investigator/normalization.py`
- `investigator/parsing.py`
- `investigator/evidence.py`
- `investigator/diagnosis.py`
- `tests/fixtures/logs/missing_dependency.log`
- `tests/fixtures/logs/pip_resolution_conflict.log`
- `tests/fixtures/logs/pytest_failure.log`
- `tests/fixtures/logs/python_syntax_runtime.log`
- `tests/fixtures/logs/generic_exit_failure.log`
- `tests/fixtures/logs/unknown_plain_text.log`
- `tests/fixtures/logs/github_actions_timestamped_groups.log`
- `tests/fixtures/logs/github_actions_unclosed_nested.log`
- `tests/fixtures/logs/ansi_crlf.log`
- `tests/fixtures/logs/truncated_malformed.log`
- `tests/fixtures/logs/empty.log` (zero-byte parser fixture)
- `tests/unit/test_normalization.py`
- `tests/unit/test_step_parsing.py`
- `tests/unit/test_evidence.py`
- `tests/unit/test_diagnosis.py`
- `tests/unit/test_cli_diagnosis.py`

**Modify:** `investigator/cli.py`, `README.md`, `PROJECT_SPEC.md`, and `PROGRESS.md`.

## TDD Tasks

1. **Normalized models:** Add sanitized fixtures and failing tests for CRLF/CR normalization, ANSI-only matching removal, line-count preservation, and empty normalized input. Then add `result_model.py` and `normalization.py` and make those tests pass.
2. **Step and observation parsing:** Add failing tests for timestamped legacy/workflow-command groups, nested/unclosed/unmatched markers, step-associated error/warning/process-exit lines, pytest summaries/IDs, imports, pip errors, tracebacks, and generic exits. Implement `parsing.py` with all source lines retained.
3. **Evidence extraction:** Add failing tests for two-line default context, configurable window, boundary clamping, step names, sanitized excerpts, and evidence/finding ID links. Implement `evidence.py`.
4. **Rule diagnosis:** Add failing tests for each taxonomy category, explicit unknown, rule IDs/actions/evidence links, conflicting root/test/exit signals, and dependency-vs-runtime precedence. Implement the proposed catalogue in `diagnosis.py`.
5. **CLI integration:** Add failing tests for Phase 2 input compatibility, structured JSON, readable terminal summary, configurable context, and no raw-secret output. Integrate the pipeline into `cli.py`; update README usage.
6. **Verification and handoff:** Run `ruff check .` and `pytest`, record actual outputs in `PROGRESS.md`, and stop before Phase 4.

The user approved the dataclass/rule proposals and report envelope before implementation. Tests and synthetic fixtures were added first, their intended red failures were observed, and implementation proceeded one task at a time. Never run commands found in fixtures or logs.

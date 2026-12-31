export type EvidenceStrength = "high" | "medium" | "low";

export interface ApiErrorBody {
  code: string;
  field: string | null;
  message: string;
}

export interface HealthResponse {
  status: "ok" | "unavailable";
  db_ready: boolean;
  schema_version: number | null;
  container_runtime: "docker" | "podman" | null;
  local_model_default_enabled: boolean;
}

export interface InvestigationSummary {
  investigation_id: string;
  created_at: string;
  investigation_status: string;
  diagnosis_status: string;
  verification_status: string;
  primary_diagnosis: string | null;
  log_format: string | null;
}

export interface InvestigationListResponse {
  items: InvestigationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface StepSpan {
  step_path: string[];
  start_line: number;
  end_line: number;
  closed: boolean;
}

export interface ExtractedFinding {
  finding_id: string;
  kind: string;
  message: string;
  line_number: number;
  step_path: string[] | null;
  test_id?: string | null;
  exit_code?: number | null;
}

export interface EvidenceItem {
  evidence_id: string;
  line_start: number;
  line_end: number;
  step_path: string[] | null;
  excerpt: string;
  finding_ids: string[];
}

export interface CorrelationResult {
  correlation_id: string;
  rule_id: string;
  relationship: "hypothesis";
  basis: string;
  evidence_ids: string[];
  commit_sha: string | null;
  file_path: string | null;
  strength: EvidenceStrength;
  hypothesis: string;
}

export interface RepositoryContext {
  status: "available" | "not_provided" | "partial" | "unavailable";
  repo_path: string | null;
  branch: string | null;
  detached: boolean | null;
  shallow: boolean | null;
  truncated_history: boolean;
  anchor_commit_sha: string | null;
  lookback_limit: number;
  workflow_files: string[];
  reason_code: string | null;
  warning_codes: string[];
}

export interface DiagnosisItem {
  diagnosis_id: string;
  rule_id: string;
  category: string;
  specificity_tier: string;
  evidence_strength: EvidenceStrength;
  rationale: string;
  evidence_ids: string[];
  rank: number;
}

export interface UnknownOutcome {
  rule_id: string;
  category: "unknown";
  rationale: string;
  evidence_ids: string[];
  evidence_strength: EvidenceStrength;
}

export interface RecommendationItem {
  recommendation_id: string;
  diagnosis_id: string | null;
  ordinal: number;
  action: string;
}

export interface ModelHypothesis {
  source: "local_model_hypothesis";
  claim: string;
  rationale: string;
  evidence_ids: string[];
}

export interface LocalModelReasoning {
  enabled: boolean;
  status:
    | "disabled"
    | "completed"
    | "unavailable"
    | "model_missing"
    | "timeout"
    | "invalid_output"
    | "rejected_endpoint"
    | "skipped_insufficient_context";
  model_name: string | null;
  endpoint: string | null;
  context_chars: number;
  context_truncated: boolean;
  duration_ms: number;
  explanation: string | null;
  hypotheses: ModelHypothesis[];
  suggested_checks: string[];
  stated_limitations: string[];
  dropped_invalid_citations_count: number;
  reason_code: string | null;
}

export interface VerificationRun {
  verification_run_id: string;
  investigation_id: string;
  check_id: "pytest" | "ruff";
  argv: string[];
  isolation_mode: "container" | "host_opt_in";
  approval_source: "interactive" | "flag";
  started_at: string;
  finished_at: string;
  duration_ms: number;
  exit_code: number | null;
  status: "passed" | "failed" | "inconclusive";
  stdout_excerpt: string;
  stderr_excerpt: string;
  stdout_truncated: boolean;
  stderr_truncated: boolean;
  reason_code: string;
}

export interface InvestigationReport {
  schema_version: 6;
  investigation: {
    investigation_id: string;
    created_at: string;
    updated_at: string;
  };
  input: {
    schema_version: 1;
    log: {
      source: string;
      source_path: string | null;
      format: string;
      redacted_text: string;
      redactions: Array<{
        type: string;
        start_offset: number;
        end_offset: number;
        line_number: number;
      }>;
    };
    repository_path: string | null;
    metadata: {
      job: string | null;
      step: string | null;
      commit: string | null;
    };
  };
  steps: StepSpan[];
  findings: ExtractedFinding[];
  evidence: EvidenceItem[];
  repository_context: RepositoryContext;
  correlations: CorrelationResult[];
  diagnoses: DiagnosisItem[];
  unknown_outcome: UnknownOutcome | null;
  recommendations: RecommendationItem[];
  lifecycle: {
    investigation_status: string;
    diagnosis_status: string;
    verification_status: "not_run" | "passed" | "failed" | "inconclusive";
  };
  verification_runs: VerificationRun[];
  local_model_reasoning: LocalModelReasoning;
}

export interface CreateInvestigationPayload {
  log_text: string;
  repository_path?: string | null;
  job?: string | null;
  step?: string | null;
  commit?: string | null;
  enable_local_model?: boolean;
  ollama_url?: string | null;
  ollama_model?: string | null;
  ollama_timeout?: number;
}

export interface VerificationPlan {
  investigation_id: string;
  check_id: "pytest" | "ruff";
  workspace_path: string;
  target_path: string;
  argv: string[];
  isolation_mode: "container" | "host_opt_in";
  runtime_name: "docker" | "podman" | null;
  image_ref: string | null;
  network_mode: "none";
  workspace_read_only: boolean;
  root_read_only: boolean;
  memory_bytes: number;
  cpus: number;
  pids_limit: number;
  timeout_seconds: number;
}

export interface VerificationPlanResponse {
  plan_id: string;
  plan_hash: string;
  expires_at: string;
  plan: VerificationPlan;
}

export interface VerificationPlanPayload {
  check_id: "pytest" | "ruff";
  target?: string | null;
  repo_path?: string | null;
  image?: string | null;
  isolation_mode?: "container" | "host_opt_in";
  timeout_seconds?: number;
}

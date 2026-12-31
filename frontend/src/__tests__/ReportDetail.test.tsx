import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { InvestigationReport } from "../api/types";
import { ReportDetail } from "../components/ReportDetail";

function makeReport(overrides?: Partial<InvestigationReport>): InvestigationReport {
  return {
    schema_version: 6,
    investigation: {
      investigation_id: "inv-abc",
      created_at: "2026-12-31T00:00:00+00:00",
      updated_at: "2026-12-31T00:00:00+00:00",
    },
    input: {
      schema_version: 1,
      log: {
        source: "stdin",
        source_path: null,
        format: "github_actions",
        redacted_text: "ModuleNotFoundError: No module named 'demo'",
        redactions: [],
      },
      repository_path: null,
      metadata: { job: "tests", step: null, commit: null },
    },
    steps: [{ step_path: ["Tests"], start_line: 1, end_line: 1, closed: true }],
    findings: [
      {
        finding_id: "finding-1",
        kind: "dependency",
        message: "No module named 'demo'",
        line_number: 1,
        step_path: ["Tests"],
      },
    ],
    evidence: [
      {
        evidence_id: "evidence-1",
        line_start: 1,
        line_end: 1,
        step_path: ["Tests"],
        excerpt: "ModuleNotFoundError: No module named 'demo'",
        finding_ids: ["finding-1"],
      },
    ],
    repository_context: {
      status: "not_provided",
      repo_path: null,
      branch: null,
      detached: null,
      shallow: null,
      truncated_history: false,
      anchor_commit_sha: null,
      lookback_limit: 10,
      workflow_files: [],
      reason_code: null,
      warning_codes: [],
    },
    correlations: [],
    diagnoses: [
      {
        diagnosis_id: "diagnosis-1",
        rule_id: "missing-dependency-v1",
        category: "missing_dependency",
        specificity_tier: "root_cause",
        evidence_strength: "high",
        rationale: "Import failed.",
        evidence_ids: ["evidence-1"],
        rank: 1,
      },
    ],
    unknown_outcome: null,
    recommendations: [
      {
        recommendation_id: "rec-1",
        diagnosis_id: "diagnosis-1",
        ordinal: 0,
        action: "Verify dependency declaration in pyproject.toml.",
      },
    ],
    lifecycle: {
      investigation_status: "completed",
      diagnosis_status: "diagnosed",
      verification_status: "not_run",
    },
    verification_runs: [],
    local_model_reasoning: {
      enabled: false,
      status: "disabled",
      model_name: null,
      endpoint: null,
      context_chars: 0,
      context_truncated: false,
      duration_ms: 0,
      explanation: null,
      hypotheses: [],
      suggested_checks: [],
      stated_limitations: [],
      dropped_invalid_citations_count: 0,
      reason_code: "flag_disabled",
    },
    ...overrides,
  };
}

describe("ReportDetail", () => {
  it("separates facts, deterministic hypotheses, model hypotheses, recommendations, and verification", () => {
    render(
      <ReportDetail
        report={makeReport()}
        onOpenVerify={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("region", { name: /observed facts/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: /deterministic hypotheses/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: /optional local model hypotheses/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: /recommendations/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: /verification outcomes/i }),
    ).toBeInTheDocument();

    expect(screen.getByText(/partial context/i)).toBeInTheDocument();
    expect(screen.getByText(/not_run/i)).toBeInTheDocument();
    expect(screen.getByText("disabled")).toBeInTheDocument();
  });

  it("renders unavailable model state and unverified hypothesis citations clearly", () => {
    const report = makeReport({
      unknown_outcome: {
        rule_id: "unknown-v1",
        category: "unknown",
        rationale: "Insufficient evidence.",
        evidence_ids: [],
        evidence_strength: "low",
      },
      diagnoses: [],
      lifecycle: {
        investigation_status: "completed",
        diagnosis_status: "insufficient_evidence",
        verification_status: "inconclusive",
      },
      local_model_reasoning: {
        enabled: true,
        status: "unavailable",
        model_name: "qwen2:0.5b",
        endpoint: "http://127.0.0.1:11434",
        context_chars: 120,
        context_truncated: false,
        duration_ms: 12,
        explanation: null,
        hypotheses: [],
        suggested_checks: [],
        stated_limitations: [],
        dropped_invalid_citations_count: 0,
        reason_code: "connection_failed",
      },
    });

    render(
      <ReportDetail report={report} onOpenVerify={vi.fn()} onDelete={vi.fn()} />,
    );

    expect(screen.getByText(/connection_failed/i)).toBeInTheDocument();
    expect(
      screen.getByText("Insufficient evidence (unknown)"),
    ).toBeInTheDocument();
    expect(screen.getByText(/inconclusive/i)).toBeInTheDocument();
  });
});

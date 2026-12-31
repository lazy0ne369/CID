import type { InvestigationReport } from "../api/types";
import { EvidenceViewer } from "./EvidenceViewer";
import { StatusBadge } from "./StatusBadge";
import styles from "./ReportDetail.module.css";

interface ReportDetailProps {
  report: InvestigationReport;
  onOpenVerify: () => void;
  onDelete: (id: string) => void;
}

export function ReportDetail({
  report,
  onOpenVerify,
  onDelete,
}: ReportDetailProps) {
  const partialRepo =
    report.repository_context.status === "not_provided" ||
    report.repository_context.status === "partial" ||
    report.repository_context.status === "unavailable";
  const model = report.local_model_reasoning;

  return (
    <div className={styles.root}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Investigation Report</h2>
          <div className={styles.meta}>
            ID: {report.investigation.investigation_id} · Schema v
            {report.schema_version}
          </div>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={onOpenVerify}
          >
            Run Verification...
          </button>
          <button
            type="button"
            className={styles.dangerBtn}
            onClick={() => onDelete(report.investigation.investigation_id)}
          >
            Delete
          </button>
        </div>
      </header>

      {/* Band 1: Observed Facts */}
      <section
        className={`${styles.band} ${styles.facts}`}
        aria-labelledby="band-facts-title"
      >
        <h3 id="band-facts-title" className={styles.bandHeading}>
          1. Observed Facts
          <StatusBadge status="available" label="direct evidence" />
        </h3>
        {report.findings.length === 0 ? (
          <p className={styles.note}>No structured failure findings extracted.</p>
        ) : (
          <ul className={styles.list}>
            {report.findings.map((finding) => (
              <li key={finding.finding_id}>
                <strong>[{finding.kind}]</strong> line {finding.line_number}:{" "}
                {finding.message}
              </li>
            ))}
          </ul>
        )}
        {report.evidence.map((item) => (
          <EvidenceViewer
            key={item.evidence_id}
            title={item.evidence_id}
            subtitle={`Lines ${item.line_start}–${item.line_end}${
              item.step_path ? ` · ${item.step_path.join(" / ")}` : ""
            }`}
            content={item.excerpt}
          />
        ))}
      </section>

      {/* Band 2: Deterministic Hypotheses */}
      <section
        className={`${styles.band} ${styles.det}`}
        aria-labelledby="band-det-title"
      >
        <h3 id="band-det-title" className={styles.bandHeading}>
          2. Deterministic Hypotheses
          <StatusBadge status={report.lifecycle.diagnosis_status} />
        </h3>
        {partialRepo && (
          <p className={styles.note}>
            Partial context: repository context is{" "}
            <strong>{report.repository_context.status}</strong>
            {report.repository_context.reason_code
              ? ` (${report.repository_context.reason_code})`
              : ""}
            . Log diagnosis is preserved.
          </p>
        )}
        {report.diagnoses.map((diag) => (
          <div key={diag.diagnosis_id} className={styles.card}>
            <div>
              <strong>
                #{diag.rank} {diag.category}
              </strong>{" "}
              ({diag.rule_id} · strength: {diag.evidence_strength})
            </div>
            <p className={styles.note}>{diag.rationale}</p>
            <div className={styles.meta}>
              Evidence: {diag.evidence_ids.join(", ") || "none"}
            </div>
          </div>
        ))}
        {report.unknown_outcome && (
          <div className={styles.card}>
            <strong>Insufficient evidence (unknown)</strong>
            <p className={styles.note}>{report.unknown_outcome.rationale}</p>
          </div>
        )}
        {report.correlations.length > 0 && (
          <div className={styles.card}>
            <strong>Repository Correlations (hypothesis only)</strong>
            <ul className={styles.list}>
              {report.correlations.map((corr) => (
                <li key={corr.correlation_id}>
                  <strong>[{corr.rule_id} · {corr.strength}]</strong>{" "}
                  {corr.hypothesis} ({corr.file_path ?? corr.commit_sha ?? "repo"})
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Band 3: Optional Local Model Hypotheses */}
      <section
        className={`${styles.band} ${styles.model}`}
        aria-labelledby="band-model-title"
      >
        <h3 id="band-model-title" className={styles.bandHeading}>
          3. Optional Local Model Hypotheses (unverified)
          <StatusBadge status={model.status} />
        </h3>
        <p className={styles.note}>
          Model: {model.model_name ?? "none"} · Reason:{" "}
          {model.reason_code ?? "none"} · Context truncated:{" "}
          {model.context_truncated ? "yes" : "no"} · Dropped invalid citations:{" "}
          {model.dropped_invalid_citations_count}
        </p>
        {model.explanation && (
          <div className={styles.card}>
            <strong>Explanation (advisory)</strong>
            <p className={styles.note}>{model.explanation}</p>
          </div>
        )}
        {model.hypotheses.map((hyp, idx) => (
          <div key={idx} className={styles.card}>
            <div>
              <strong>{hyp.claim}</strong>{" "}
              <span className={styles.meta}>[{hyp.source}]</span>
            </div>
            <p className={styles.note}>{hyp.rationale}</p>
            <div className={styles.meta}>
              Cited evidence: {hyp.evidence_ids.join(", ")}
            </div>
          </div>
        ))}
        {model.suggested_checks.length > 0 && (
          <div className={styles.card}>
            <strong>Model Suggested Checks (advisory text only)</strong>
            <ul className={styles.list}>
              {model.suggested_checks.map((check, idx) => (
                <li key={idx}>{check}</li>
              ))}
            </ul>
          </div>
        )}
        {model.stated_limitations.length > 0 && (
          <div className={styles.card}>
            <strong>Stated Limitations</strong>
            <ul className={styles.list}>
              {model.stated_limitations.map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Band 4: Recommendations */}
      <section
        className={`${styles.band} ${styles.rec}`}
        aria-labelledby="band-rec-title"
      >
        <h3 id="band-rec-title" className={styles.bandHeading}>
          4. Recommendations (advisory)
        </h3>
        {report.recommendations.length === 0 ? (
          <p className={styles.note}>No recommendations generated.</p>
        ) : (
          <ol className={styles.list}>
            {report.recommendations.map((rec) => (
              <li key={rec.recommendation_id}>{rec.action}</li>
            ))}
          </ol>
        )}
      </section>

      {/* Band 5: Verification Outcomes */}
      <section
        className={`${styles.band} ${styles.verify}`}
        aria-labelledby="band-verify-title"
      >
        <h3 id="band-verify-title" className={styles.bandHeading}>
          5. Verification Outcomes
          <StatusBadge status={report.lifecycle.verification_status} />
        </h3>
        {report.verification_runs.length === 0 ? (
          <p className={styles.note}>
            {report.lifecycle.verification_status === "not_run"
              ? 'Verification has not run. Use "Run Verification..." to preview and explicitly approve an allowlisted check.'
              : "No verification run details recorded."}
          </p>
        ) : (
          report.verification_runs.map((run) => (
            <div key={run.verification_run_id} className={styles.card}>
              <div className={styles.actions}>
                <StatusBadge status={run.status} />
                <strong>{run.check_id}</strong>
                <span className={styles.meta}>
                  mode={run.isolation_mode} · reason={run.reason_code} ·{" "}
                  {run.duration_ms}ms
                </span>
              </div>
              <EvidenceViewer
                title={`Command: ${run.argv.join(" ")}`}
                subtitle={`exit=${run.exit_code ?? "none"}`}
                content={
                  run.stdout_excerpt || run.stderr_excerpt
                    ? [
                        run.stdout_excerpt && `STDOUT:\n${run.stdout_excerpt}`,
                        run.stderr_excerpt && `STDERR:\n${run.stderr_excerpt}`,
                      ]
                        .filter(Boolean)
                        .join("\n\n")
                    : "(no output captured)"
                }
              />
            </div>
          ))
        )}
      </section>
    </div>
  );
}

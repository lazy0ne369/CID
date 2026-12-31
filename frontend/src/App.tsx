import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  createInvestigation,
  createVerificationPlan,
  deleteInvestigation,
  executeVerification,
  getHealth,
  getInvestigation,
  listInvestigations,
} from "./api/client";
import type {
  CreateInvestigationPayload,
  HealthResponse,
  InvestigationReport,
  InvestigationSummary,
  VerificationPlanPayload,
} from "./api/types";
import { HealthBanner } from "./components/HealthBanner";
import { InvestigationForm } from "./components/InvestigationForm";
import { InvestigationList } from "./components/InvestigationList";
import { ReportDetail } from "./components/ReportDetail";
import { VerificationModal } from "./components/VerificationModal";
import layout from "./components/Layout.module.css";

const PAGE_LIMIT = 50;

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [items, setItems] = useState<InvestigationSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [selectedReport, setSelectedReport] =
    useState<InvestigationReport | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<ApiError | Error | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [showVerify, setShowVerify] = useState(false);

  const refreshHistory = useCallback(async (nextOffset = 0) => {
    const data = await listInvestigations(PAGE_LIMIT, nextOffset);
    setItems(data.items);
    setTotal(data.total);
    setOffset(data.offset);
  }, []);

  useEffect(() => {
    void getHealth()
      .then((res) => {
        setHealth(res);
        setHealthError(null);
      })
      .catch((err) => {
        setHealthError(
          err instanceof Error ? err.message : "Could not reach local API.",
        );
      });
    void refreshHistory(0).catch(() => {
      // Handled via health banner when backend is unavailable.
    });
  }, [refreshHistory]);

  async function handleSubmit(payload: CreateInvestigationPayload) {
    setIsSubmitting(true);
    setSubmitError(null);
    setStatusNotice("Running investigation...");
    try {
      const report = await createInvestigation(payload);
      setSelectedReport(report);
      setStatusNotice("Investigation completed.");
      await refreshHistory(0);
    } catch (err) {
      setSubmitError(err instanceof Error ? err : new Error("Request failed."));
      setStatusNotice(null);
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSelect(id: string) {
    setStatusNotice("Loading investigation...");
    try {
      const report = await getInvestigation(id);
      setSelectedReport(report);
      setStatusNotice(null);
    } catch (err) {
      setStatusNotice(
        err instanceof Error ? err.message : "Could not load investigation.",
      );
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteInvestigation(id);
      if (selectedReport?.investigation.investigation_id === id) {
        setSelectedReport(null);
      }
      setStatusNotice("Investigation deleted.");
      await refreshHistory(offset);
    } catch (err) {
      setStatusNotice(
        err instanceof Error ? err.message : "Could not delete investigation.",
      );
    }
  }

  async function handleExecuteVerification(planId: string, planHash: string) {
    if (!selectedReport) return;
    const invId = selectedReport.investigation.investigation_id;
    await executeVerification(invId, planId, planHash);
    setShowVerify(false);
    const updated = await getInvestigation(invId);
    setSelectedReport(updated);
    await refreshHistory(offset);
    setStatusNotice(`Verification finished: ${updated.lifecycle.verification_status}.`);
  }

  return (
    <div className={layout.shell}>
      <header className={layout.topbar}>
        <div className={layout.brandRow}>
          <h1 className={layout.brand}>CI/CD Failure Investigator</h1>
          <p className={layout.subtitle}>
            Local-only, deterministic-first · CLI remains primary
          </p>
        </div>
        <HealthBanner health={health} error={healthError} />
      </header>

      <main id="main-content" className={layout.main}>
        <aside className={layout.sidebar} aria-label="Investigation history">
          <InvestigationList
            items={items}
            total={total}
            limit={PAGE_LIMIT}
            offset={offset}
            selectedId={selectedReport?.investigation.investigation_id ?? null}
            onSelect={handleSelect}
            onDelete={handleDelete}
            onPageChange={(next) => {
              void refreshHistory(next);
            }}
          />
        </aside>

        <div className={layout.content}>
          {statusNotice && (
            <div className={layout.statusMessage} role="status" aria-live="polite">
              {statusNotice}
            </div>
          )}

          <InvestigationForm
            onSubmit={handleSubmit}
            isSubmitting={isSubmitting}
            error={submitError}
          />

          {selectedReport && (
            <ReportDetail
              report={selectedReport}
              onOpenVerify={() => setShowVerify(true)}
              onDelete={handleDelete}
            />
          )}
        </div>
      </main>

      {showVerify && selectedReport && (
        <VerificationModal
          investigationId={selectedReport.investigation.investigation_id}
          defaultRepoPath={selectedReport.input.repository_path}
          onCreatePlan={(payload: VerificationPlanPayload) =>
            createVerificationPlan(
              selectedReport.investigation.investigation_id,
              payload,
            )
          }
          onExecute={handleExecuteVerification}
          onClose={() => setShowVerify(false)}
        />
      )}
    </div>
  );
}

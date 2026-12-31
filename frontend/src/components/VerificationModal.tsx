import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import type {
  VerificationPlanPayload,
  VerificationPlanResponse,
} from "../api/types";
import styles from "./VerificationModal.module.css";

interface VerificationModalProps {
  investigationId: string;
  defaultRepoPath: string | null;
  onCreatePlan: (payload: VerificationPlanPayload) => Promise<VerificationPlanResponse>;
  onExecute: (planId: string, planHash: string) => Promise<void>;
  onClose: () => void;
}

export function VerificationModal({
  investigationId,
  defaultRepoPath,
  onCreatePlan,
  onExecute,
  onClose,
}: VerificationModalProps) {
  const [checkId, setCheckId] = useState<"pytest" | "ruff">("pytest");
  const [target, setTarget] = useState("tests");
  const [repoPath, setRepoPath] = useState(defaultRepoPath ?? "");
  const [image, setImage] = useState("");
  const [isolationMode, setIsolationMode] = useState<"container" | "host_opt_in">(
    "container",
  );
  const [timeoutSeconds, setTimeoutSeconds] = useState(60);
  const [plan, setPlan] = useState<VerificationPlanResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      previous?.focus();
    };
  }, [onClose]);

  async function handlePreview() {
    setBusy(true);
    setError(null);
    try {
      const response = await onCreatePlan({
        check_id: checkId,
        target: target.trim() || null,
        repo_path: repoPath.trim() || null,
        image: image.trim() || null,
        isolation_mode: isolationMode,
        timeout_seconds: timeoutSeconds,
      });
      setPlan(response);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : "Could not create verification plan.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    if (!plan) return;
    setBusy(true);
    setError(null);
    try {
      await onExecute(plan.plan_id, plan.plan_hash);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : "Verification execution failed.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.backdrop}>
      <div
        ref={dialogRef}
        className={styles.dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="verify-modal-title"
        tabIndex={-1}
      >
        <h2 id="verify-modal-title" className={styles.title}>
          Verify Investigation ({investigationId.slice(0, 8)})
        </h2>

        {error && (
          <div className={styles.alert} role="alert">
            {error}
          </div>
        )}

        {!plan ? (
          <>
            <div className={styles.field}>
              <label className={styles.label} htmlFor="verify-check">
                Allowlisted check
              </label>
              <select
                id="verify-check"
                className={styles.select}
                value={checkId}
                onChange={(e) => setCheckId(e.target.value as "pytest" | "ruff")}
              >
                <option value="pytest">pytest</option>
                <option value="ruff">ruff</option>
              </select>
            </div>
            <div className={styles.field}>
              <label htmlFor="verify-target">Relative target</label>
              <input
                id="verify-target"
                className={styles.input}
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              />
            </div>
            <div className={styles.field}>
              <label htmlFor="verify-repo">Local repository path</label>
              <input
                id="verify-repo"
                className={styles.input}
                value={repoPath}
                onChange={(e) => setRepoPath(e.target.value)}
              />
            </div>
            <div className={styles.field}>
              <label htmlFor="verify-mode">Isolation mode</label>
              <select
                id="verify-mode"
                className={styles.select}
                value={isolationMode}
                onChange={(e) =>
                  setIsolationMode(e.target.value as "container" | "host_opt_in")
                }
              >
                <option value="container">container (default, fail-closed)</option>
                <option value="host_opt_in">
                  host_opt_in (requires --enable-http-host-execution)
                </option>
              </select>
            </div>
            {isolationMode === "container" && (
              <div className={styles.field}>
                <label htmlFor="verify-image">Local container image</label>
                <input
                  id="verify-image"
                  className={styles.input}
                  value={image}
                  onChange={(e) => setImage(e.target.value)}
                  placeholder="local/python-checks:latest"
                />
              </div>
            )}
            <div className={styles.field}>
              <label htmlFor="verify-timeout">Timeout (1–300 seconds)</label>
              <input
                id="verify-timeout"
                className={styles.input}
                type="number"
                min={1}
                max={300}
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(Number(e.target.value))}
              />
            </div>
            <div className={styles.actions}>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={onClose}
              >
                Cancel
              </button>
              <button
                type="button"
                className={styles.primaryBtn}
                disabled={busy}
                onClick={handlePreview}
              >
                {busy ? "Preparing..." : "Preview Plan"}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className={styles.planBox}>
              <div>
                <strong>Dry-run plan ready (nothing has executed yet).</strong>
              </div>
              <div className={styles.mono}>
                Command: {plan.plan.argv.join(" ")}
              </div>
              <div>Workspace: {plan.plan.workspace_path}</div>
              <div>
                Isolation: {plan.plan.isolation_mode} · Network:{" "}
                {plan.plan.network_mode} · Read-only workspace:{" "}
                {plan.plan.workspace_read_only ? "yes" : "no"} · Timeout:{" "}
                {plan.plan.timeout_seconds}s
              </div>
              <div className={styles.mono}>Expires: {plan.expires_at}</div>
              <div className={styles.mono}>Plan hash: {plan.plan_hash}</div>
            </div>
            <div className={styles.actions}>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={() => setPlan(null)}
              >
                Back
              </button>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={onClose}
              >
                Cancel
              </button>
              <button
                type="button"
                className={styles.primaryBtn}
                disabled={busy}
                onClick={handleConfirm}
              >
                {busy ? "Running..." : "Confirm and Run"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

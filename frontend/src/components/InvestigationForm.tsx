import { type ChangeEvent, type FormEvent, useState } from "react";
import { ApiError } from "../api/client";
import type { CreateInvestigationPayload } from "../api/types";
import styles from "./InvestigationForm.module.css";

interface InvestigationFormProps {
  onSubmit: (payload: CreateInvestigationPayload) => Promise<void>;
  isSubmitting: boolean;
  error: ApiError | Error | null;
}

export function InvestigationForm({
  onSubmit,
  isSubmitting,
  error,
}: InvestigationFormProps) {
  const [logText, setLogText] = useState("");
  const [repositoryPath, setRepositoryPath] = useState("");
  const [job, setJob] = useState("");
  const [step, setStep] = useState("");
  const [commit, setCommit] = useState("");
  const [enableLocalModel, setEnableLocalModel] = useState(false);
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [ollamaModel, setOllamaModel] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  async function handleFileUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const content = await file.text();
      setLogText(content);
      setLocalError(null);
    } catch {
      setLocalError("Could not read selected file.");
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!logText.trim()) {
      setLocalError("Please enter or upload a CI/CD log before investigating.");
      return;
    }
    setLocalError(null);
    await onSubmit({
      log_text: logText,
      repository_path: repositoryPath.trim() || null,
      job: job.trim() || null,
      step: step.trim() || null,
      commit: commit.trim() || null,
      enable_local_model: enableLocalModel,
      ollama_url: enableLocalModel ? ollamaUrl.trim() || null : null,
      ollama_model: enableLocalModel ? ollamaModel.trim() || null : null,
    });
  }

  const displayedError = localError
    ? localError
    : error instanceof ApiError
      ? `${error.code}: ${error.message}`
      : error?.message ?? null;

  return (
    <form className={styles.form} onSubmit={handleSubmit} noValidate>
      <h2 className={styles.heading}>New Investigation</h2>

      {displayedError && (
        <div className={styles.alert} role="alert">
          <strong>Input error:</strong> {displayedError}
        </div>
      )}

      <div className={styles.field}>
        <label className={styles.label} htmlFor="log-text">
          Pipeline Log
        </label>
        <textarea
          id="log-text"
          className={styles.textarea}
          value={logText}
          onChange={(e) => setLogText(e.target.value)}
          placeholder="Paste GitHub Actions or plain-text build/test log output..."
          aria-describedby="log-help"
        />
        <span id="log-help" className={styles.helper}>
          Maximum 5,000,000 UTF-8 bytes. Common secrets are redacted before
          storage or display.
        </span>
      </div>

      <div className={styles.field}>
        <label className={styles.label} htmlFor="log-file-upload">
          Or upload log file (.log, .txt)
        </label>
        <input
          id="log-file-upload"
          type="file"
          accept=".log,.txt,text/plain"
          onChange={handleFileUpload}
        />
      </div>

      <div className={styles.grid}>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="repo-path">
            Local repo path (optional)
          </label>
          <input
            id="repo-path"
            className={styles.input}
            value={repositoryPath}
            onChange={(e) => setRepositoryPath(e.target.value)}
            placeholder="D:\path\to\repo"
          />
        </div>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="meta-job">
            Job (optional)
          </label>
          <input
            id="meta-job"
            className={styles.input}
            value={job}
            onChange={(e) => setJob(e.target.value)}
          />
        </div>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="meta-step">
            Step (optional)
          </label>
          <input
            id="meta-step"
            className={styles.input}
            value={step}
            onChange={(e) => setStep(e.target.value)}
          />
        </div>
        <div className={styles.field}>
          <label className={styles.label} htmlFor="meta-commit">
            Commit SHA (optional)
          </label>
          <input
            id="meta-commit"
            className={styles.input}
            value={commit}
            onChange={(e) => setCommit(e.target.value)}
          />
        </div>
      </div>

      <div className={styles.modelBox}>
        <label className={styles.checkboxRow}>
          <input
            type="checkbox"
            checked={enableLocalModel}
            onChange={(e) => setEnableLocalModel(e.target.checked)}
          />
          <span>Enable optional local model reasoning (Ollama loopback only)</span>
        </label>
        {enableLocalModel && (
          <div className={styles.grid}>
            <div className={styles.field}>
              <label className={styles.label} htmlFor="ollama-url">
                Ollama loopback URL
              </label>
              <input
                id="ollama-url"
                className={styles.input}
                value={ollamaUrl}
                onChange={(e) => setOllamaUrl(e.target.value)}
              />
            </div>
            <div className={styles.field}>
              <label className={styles.label} htmlFor="ollama-model">
                Model name
              </label>
              <input
                id="ollama-model"
                className={styles.input}
                value={ollamaModel}
                onChange={(e) => setOllamaModel(e.target.value)}
                placeholder="e.g. qwen2:0.5b"
              />
            </div>
          </div>
        )}
      </div>

      <div className={styles.actions}>
        <button className={styles.submit} type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Investigating..." : "Investigate"}
        </button>
        <span aria-live="polite" className={styles.helper}>
          {isSubmitting ? "Running deterministic analysis..." : ""}
        </span>
      </div>
    </form>
  );
}

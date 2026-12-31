import type { HealthResponse } from "../api/types";
import { StatusBadge } from "./StatusBadge";
import styles from "./HealthBanner.module.css";

interface HealthBannerProps {
  health: HealthResponse | null;
  error: string | null;
}

export function HealthBanner({ health, error }: HealthBannerProps) {
  if (error) {
    return (
      <div className={styles.banner} role="status" aria-live="polite">
        <StatusBadge status="unavailable" label="API unreachable" />
        <span className={styles.muted}>{error}</span>
      </div>
    );
  }
  if (!health) {
    return (
      <div className={styles.banner} role="status" aria-live="polite">
        <StatusBadge status="not_run" label="Checking backend..." />
      </div>
    );
  }
  return (
    <div className={styles.banner} role="status" aria-live="polite">
      <div className={styles.item}>
        <span className={styles.muted}>DB:</span>
        <StatusBadge
          status={health.db_ready ? "ok" : "unavailable"}
          label={health.db_ready ? "ready" : "unavailable"}
        />
      </div>
      {health.schema_version !== null && (
        <span className={styles.muted}>Schema v{health.schema_version}</span>
      )}
      <div className={styles.item}>
        <span className={styles.muted}>Container runtime:</span>
        <StatusBadge
          status={health.container_runtime ? "available" : "unavailable"}
          label={health.container_runtime ?? "none detected"}
        />
      </div>
      <div className={styles.item}>
        <span className={styles.muted}>Local model default:</span>
        <StatusBadge
          status={health.local_model_default_enabled ? "available" : "disabled"}
          label={health.local_model_default_enabled ? "enabled" : "disabled"}
        />
      </div>
    </div>
  );
}

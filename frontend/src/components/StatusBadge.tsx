import styles from "./StatusBadge.module.css";

interface StatusBadgeProps {
  status: string;
  label?: string;
}

function getAppearance(status: string): { tone: keyof typeof styles; icon: string } {
  switch (status) {
    case "passed":
    case "completed":
    case "diagnosed":
    case "available":
    case "ok":
      return { tone: "ok", icon: "✓" };
    case "failed":
    case "unavailable":
    case "rejected_endpoint":
    case "invalid_output":
    case "model_missing":
      return { tone: "err", icon: "✕" };
    case "inconclusive":
    case "partial":
    case "insufficient_evidence":
    case "unknown":
    case "timeout":
    case "skipped_insufficient_context":
      return { tone: "warn", icon: "⚠" };
    case "disabled":
      return { tone: "neutral", icon: "⊘" };
    default:
      return { tone: "neutral", icon: "○" };
  }
}

export function StatusBadge({ status, label }: StatusBadgeProps) {
  const { tone, icon } = getAppearance(status);
  return (
    <span className={`${styles.badge} ${styles[tone]}`}>
      <span aria-hidden="true">{icon}</span>
      <span>{label ?? status}</span>
    </span>
  );
}

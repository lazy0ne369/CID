import styles from "./EvidenceViewer.module.css";

interface EvidenceViewerProps {
  title: string;
  subtitle?: string;
  content: string;
}

export function EvidenceViewer({ title, subtitle, content }: EvidenceViewerProps) {
  return (
    <div className={styles.wrapper}>
      <div className={styles.meta}>
        <strong>{title}</strong>
        {subtitle && <span>{subtitle}</span>}
      </div>
      <pre className={styles.code} tabIndex={0} aria-label={title}>
        <code>{content || "(empty)"}</code>
      </pre>
    </div>
  );
}

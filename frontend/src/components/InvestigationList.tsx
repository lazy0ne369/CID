import type { InvestigationSummary } from "../api/types";
import { StatusBadge } from "./StatusBadge";
import styles from "./InvestigationList.module.css";

interface InvestigationListProps {
  items: InvestigationSummary[];
  total: number;
  limit: number;
  offset: number;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onPageChange: (nextOffset: number) => void;
}

export function InvestigationList({
  items,
  total,
  limit,
  offset,
  selectedId,
  onSelect,
  onDelete,
  onPageChange,
}: InvestigationListProps) {
  return (
    <section className={styles.panel} aria-labelledby="history-heading">
      <div className={styles.row}>
        <h2 id="history-heading" className={styles.heading}>
          Saved Investigations ({total})
        </h2>
      </div>
      {items.length === 0 ? (
        <p>No investigations saved yet. Submit a log to start.</p>
      ) : (
        <ul className={styles.list}>
          {items.map((item) => {
            const isActive = item.investigation_id === selectedId;
            return (
              <li
                key={item.investigation_id}
                className={`${styles.item} ${isActive ? styles.active : ""}`}
              >
                <button
                  type="button"
                  className={styles.selectBtn}
                  onClick={() => onSelect(item.investigation_id)}
                  aria-current={isActive ? "true" : undefined}
                >
                  <strong>{item.primary_diagnosis ?? item.diagnosis_status}</strong>
                  <span className={styles.id}>{item.investigation_id}</span>
                </button>
                <div className={styles.row}>
                  <StatusBadge status={item.verification_status} />
                  <button
                    type="button"
                    className={styles.deleteBtn}
                    onClick={() => onDelete(item.investigation_id)}
                    aria-label={`Delete investigation ${item.investigation_id}`}
                  >
                    Delete
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {total > limit && (
        <div className={styles.pagination}>
          <button
            type="button"
            className={styles.pageBtn}
            disabled={offset === 0}
            onClick={() => onPageChange(Math.max(0, offset - limit))}
          >
            Previous
          </button>
          <span>
            {offset + 1}–{Math.min(offset + items.length, total)} of {total}
          </span>
          <button
            type="button"
            className={styles.pageBtn}
            disabled={offset + limit >= total}
            onClick={() => onPageChange(offset + limit)}
          >
            Next
          </button>
        </div>
      )}
    </section>
  );
}

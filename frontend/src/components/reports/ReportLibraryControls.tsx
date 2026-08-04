/**
 * ReportLibraryControls — search for the saved-analysis rail.
 *
 * Pure presentational; the parent owns the query/filter state and applies them
 * client-side over the already-loaded threads (no backend call, no new field).
 * Search matches title/report-type only (display-safe saved fields).
 */
import { MpIcon } from "../shared/mp";

interface ReportLibraryControlsProps {
  query: string;
  onQueryChange: (value: string) => void;
}

export default function ReportLibraryControls({
  query,
  onQueryChange,
}: ReportLibraryControlsProps) {
  return (
    <div style={styles.wrap}>
      <div style={styles.searchWrap}>
        <MpIcon name="search" size={14} style={styles.searchIcon} />
        <input
          type="search"
          className="report-rail-search"
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          placeholder="Search title or type"
          aria-label="Search saved reports"
          style={styles.input}
        />
        {query !== "" && (
          <button
            type="button"
            className="report-rail-clear"
            onClick={() => onQueryChange("")}
            aria-label="Clear search"
            style={styles.clearBtn}
          >
            <MpIcon name="x" size={13} />
          </button>
        )}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  wrap: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-2)",
    minWidth: 0,
  },
  searchWrap: {
    position: "relative",
    display: "flex",
    alignItems: "center",
    minWidth: 0,
  },
  searchIcon: {
    position: "absolute",
    left: 10,
    color: "var(--mp-mute)",
    pointerEvents: "none",
  },
  input: {
    // border + hover/focus live in the .report-rail-search class so the
    // accent ring can override the rest-state border.
    width: "100%",
    minWidth: 0,
    boxSizing: "border-box",
    appearance: "none",
    font: "inherit",
    fontSize: "var(--font-size-sm)",
    color: "var(--mp-ink)",
    background: "var(--reports-card-surface)",
    borderRadius: "var(--radius-sm)",
    padding: "var(--space-2) 30px var(--space-2) 30px",
  },
  clearBtn: {
    // color + hover/focus live in the .report-rail-clear class.
    position: "absolute",
    right: 6,
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    appearance: "none",
    border: 0,
    background: "transparent",
    cursor: "pointer",
    padding: 4,
    borderRadius: "var(--radius-sm)",
  },
};
